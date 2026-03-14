import numpy as np
import cvxpy as cp
import pandas as pd
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Union

from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.utils.validation import (
    check_is_fitted,
    check_array,
    validate_data,
    FLOAT_DTYPES,
)


class AllocationMethod(Enum):
    """Method to use for discrete allocation optimization."""

    GREEDY = "greedy"
    LINEAR_PROGRAMMING = "lp"


@dataclass
class AllocationResult:
    """Contains the results of a discrete allocation optimization."""

    shares: np.ndarray
    remaining_cash: float
    rmse: float
    realized_weights: np.ndarray


class DiscreteAllocationTransformer(TransformerMixin, BaseEstimator):
    """
    Transforms continuous portfolio weights into discrete share allocations.

    Parameters
    ----------
    total_value : float, default=10000
        Total portfolio value to allocate.
    method : {'lp', 'greedy'}, default='lp'
        Optimization method to use.
    short_ratio : float, optional
        Fixed short ratio for long-short portfolios. If None, computed per-sample.
    asset_names : list of str, optional
        Names of assets. Must match half the input features when using DataFrames.

    Attributes
    ----------
    n_features_in_ : int
        Number of input features.
    asset_names_ : ndarray of str
        Names of assets (inferred from input or parameters).
    feature_names_in_ : ndarray of str
        Names of input features when available.
    """

    def __init__(
        self,
        total_value: float = 10_000,
        method: str = "greedy",
        short_ratio: Optional[float] = None,
        asset_names: Optional[List[str]] = None,
    ):
        if method not in AllocationMethod._value2member_map_:
            raise ValueError(f"method must be in {[m.value for m in AllocationMethod]}")
        self.method = AllocationMethod(method)
        self.total_value = total_value
        self.short_ratio = short_ratio
        self.asset_names = asset_names

    def _validate_input(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Validate and split input into weights and prices."""
        if X.shape[1] % 2 != 0:
            raise ValueError("X must have even number of columns (weights + prices)")

        n_assets = X.shape[1] // 2
        weights = X[:, :n_assets]
        prices = X[:, n_assets:]

        if not np.allclose(weights.sum(axis=1), 1.0, rtol=1e-4):
            raise ValueError("Weights must sum to 1.0 per sample")
        if (prices <= 0).any():
            raise ValueError("All prices must be positive")

        return weights, prices

    def _optimize_portfolio(
        self, weights: np.ndarray, prices: np.ndarray
    ) -> AllocationResult:
        """Optimize a single portfolio allocation."""
        n_assets = len(weights)
        method = AllocationMethod(self.method)

        # Handle long-short portfolios
        if np.any(weights < 0):
            # Split into long and short components
            long_mask = weights >= 0
            short_mask = ~long_mask

            # Normalize weights
            long_weights = weights[long_mask]
            short_weights = -weights[short_mask]
            long_weights = long_weights / long_weights.sum()
            short_weights = short_weights / short_weights.sum()

            short_ratio = (
                self.short_ratio
                if self.short_ratio is not None
                else abs(weights[weights < 0].sum())
            )

            # Optimize each side
            long_value = self.total_value * (1 + short_ratio)
            short_value = self.total_value * short_ratio

            long_result = self._optimize_single(
                long_weights, prices[long_mask], long_value, method
            )
            short_result = self._optimize_single(
                short_weights, prices[short_mask], short_value, method
            )

            # Combine results
            shares = np.zeros(n_assets)
            shares[long_mask] = long_result.shares
            shares[short_mask] = -short_result.shares
            remaining_cash = long_result.remaining_cash + short_result.remaining_cash

            # Compute final metrics
            position_values = shares * prices
            total_invested = position_values.sum()
            realized_weights = (
                position_values / total_invested
                if total_invested != 0
                else np.zeros_like(shares)
            )
            rmse = np.sqrt(np.mean((weights - realized_weights) ** 2))

        else:
            result = self._optimize_single(weights, prices, self.total_value, method)
            shares = result.shares
            remaining_cash = result.remaining_cash
            realized_weights = result.realized_weights
            rmse = result.rmse

        return AllocationResult(
            shares=shares,
            remaining_cash=remaining_cash,
            rmse=rmse,
            realized_weights=realized_weights,
        )

    def _optimize_single(
        self,
        weights: np.ndarray,
        prices: np.ndarray,
        total_value: float,
        method: AllocationMethod,
    ) -> AllocationResult:
        """Optimize a single long-only portfolio."""
        if method == AllocationMethod.GREEDY:
            return self._optimize_greedy(weights, prices, total_value)
        else:
            return self._optimize_lp(weights, prices, total_value)

    def _optimize_greedy(
        self, weights: np.ndarray, prices: np.ndarray, total_value: float
    ) -> AllocationResult:
        """Implement greedy optimization algorithm."""
        n_assets = len(weights)
        available_funds = total_value
        shares = np.zeros(n_assets, dtype=int)

        # First pass: Buy maximum possible shares within weight constraints
        for i in range(n_assets):
            target_value = weights[i] * total_value
            shares[i] = int(target_value / prices[i])
            available_funds -= shares[i] * prices[i]

        # Second pass: Iteratively buy shares to minimize weight deviation
        while available_funds > min(prices):
            position_values = shares * prices
            total_invested = position_values.sum()
            current_weights = (
                position_values / total_invested
                if total_invested > 0
                else np.zeros_like(shares)
            )

            weight_deficit = weights - current_weights
            affordable = prices <= available_funds

            if not affordable.any():
                break

            deficit_masked = np.where(affordable, weight_deficit, -np.inf)
            i = np.argmax(deficit_masked)

            shares[i] += 1
            available_funds -= prices[i]

        # Compute final metrics
        position_values = shares * prices
        total_invested = position_values.sum()
        realized_weights = (
            position_values / total_invested
            if total_invested > 0
            else np.zeros_like(shares)
        )
        rmse = np.sqrt(np.mean((weights - realized_weights) ** 2))

        return AllocationResult(
            shares=shares,
            remaining_cash=available_funds,
            rmse=rmse,
            realized_weights=realized_weights,
        )

    def _optimize_lp(
        self, weights: np.ndarray, prices: np.ndarray, total_value: float
    ) -> AllocationResult:
        """Implement linear programming optimization."""
        n_assets = len(weights)

        # Define variables
        x = cp.Variable(n_assets, integer=True)
        r = total_value - prices @ x  # remaining cash

        # Define objective and constraints
        eta = weights * total_value - cp.multiply(x, prices)
        u = cp.Variable(n_assets)  # auxiliary variables for absolute value

        constraints = [eta <= u, eta >= -u, x >= 0, r >= 0]

        objective = cp.Minimize(cp.sum(u) + r)

        # Solve optimization problem
        prob = cp.Problem(objective, constraints)
        try:
            prob.solve()

            if prob.status not in {"optimal", "optimal_inaccurate"}:
                raise ValueError("LP optimization failed to converge")

            shares = np.rint(x.value).astype(int)
            remaining_cash = float(r.value)

            # Compute metrics
            position_values = shares * prices
            total_invested = position_values.sum()
            realized_weights = (
                position_values / total_invested
                if total_invested > 0
                else np.zeros_like(shares)
            )
            rmse = np.sqrt(np.mean((weights - realized_weights) ** 2))

            return AllocationResult(
                shares=shares,
                remaining_cash=remaining_cash,
                rmse=rmse,
                realized_weights=realized_weights,
            )

        except Exception as e:
            raise ValueError(f"LP optimization failed: {str(e)}")

    def fit(self, X: Union[np.ndarray, pd.DataFrame], y=None) -> "DiscreteAllocationTransformer":
        X = validate_data(self, X, dtype=FLOAT_DTYPES, ensure_min_features=2)
        weights, prices = self._validate_input(X)
        n_assets = weights.shape[1]

        # Handle asset names
        if self.asset_names is not None:
            if len(self.asset_names) != n_assets:
                raise ValueError(f"asset_names length must match {n_assets}")
            self.asset_names_ = np.asarray(self.asset_names)
        else:
            # Infer default asset names
            self.asset_names_ = np.array([f"asset_{i}" for i in range(n_assets)])

        return self


    def transform(self, X: Union[np.ndarray, pd.DataFrame]) -> np.ndarray:
        check_is_fitted(self)
        X = check_array(X, dtype=FLOAT_DTYPES)
        weights, prices = self._validate_input(X)

        # Optimize each portfolio
        results = [self._optimize_portfolio(w, p) for w, p in zip(weights, prices)]

        # Extract shares and remaining cash
        shares_list = [r.shares for r in results]
        remaining_cash_list = [r.remaining_cash for r in results]

        # Combine shares and remaining cash into a single array
        return np.column_stack(shares_list + [remaining_cash_list])

    def get_feature_names_out(self, input_features=None) -> np.ndarray:
        check_is_fitted(self)
        return np.append(
            np.char.add(self.asset_names_, "_shares"), 
            "remaining_cash"
        )

    def get_feature_names_out(self, asset_names=None):
        """Get output feature names."""
        check_is_fitted(self)
        n_assets = self.n_features_in_ // 2
        return np.array([f"{self.asset_names[i]} shares" for i in range(n_assets)] + ["remaining_cash"])


import numpy as np
import pandas as pd

# Example data
n_portfolios = 3
n_assets = 3

# Create sample data
weights = np.array(
    [
        [0.3, 0.4, 0.3],  # Portfolio 1 (long-only)
        [0.5, 0.2, 0.3],  # Portfolio 2 (long-only)
        [0.6, -0.2, 0.6],  # Portfolio 3 (long-short)
    ]
)
prices = np.array(
    [
        [150.0, 2800.0, 280.0],  # Prices for Portfolio 1
        [151.0, 2795.0, 282.0],  # Prices for Portfolio 2
        [152.0, 2805.0, 281.0],  # Prices for Portfolio 3
    ]
)

# Combine weights and prices into a single input array
X = np.column_stack([weights, prices])

# Optionally, use a DataFrame for better feature naming
asset_names = ["AAPL", "GOOGL", "MSFT"]  # Must match n_assets
feature_names = [f"{name}_weight" for name in asset_names] + [
    f"{name}_price" for name in asset_names
]
X_df = pd.DataFrame(X, columns=feature_names)

# Create the transformer
transformer = DiscreteAllocationTransformer(
    total_value=10_000,  # Total portfolio value
    method="lp",  # Use linear programming for optimization
    asset_names=asset_names,  # Provide asset names for better output
)

# Fit and transform the data
transformer.fit(X_df)  # Fit the transformer (validates input and stores feature names)
X_transformed = transformer.transform(X_df)  # Transform weights and prices into shares

# Get output feature names
output_feature_names = transformer.get_feature_names_out()

# Display results
results_df = pd.DataFrame(X_transformed, columns=output_feature_names)
print("Discrete Allocation Results:")
print(results_df)