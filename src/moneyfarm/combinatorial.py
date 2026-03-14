import numpy as np
import pandas as pd
from numpy.typing import ArrayLike
from itertools import combinations
from skfolio.portfolio import Portfolio
from skfolio.optimization import MeanRisk, ObjectiveFunction
from skfolio.measures import RiskMeasure


def get_topk_columns(df: pd.DataFrame, k: int, sign:int=1) -> pd.DataFrame:
    """
    For each row in the DataFrame, find the top k columns based on their values.

    Parameters:
    -----------
    df : pd.DataFrame
        Input DataFrame
    k : int
        Number of top columns to return

    Returns:
    --------
    pd.DataFrame
        DataFrame with the same index as input, containing the names of top k columns
        for each row and their corresponding values
    """
    # Get the column names and values for top k elements in each row
    top_k_indices = np.argsort(-df.values*sign, axis=1)[:, :k]
    top_k_values = np.take_along_axis(df.values, top_k_indices, axis=1)

    # Get the column names for each position
    column_names = np.array(df.columns)
    top_k_columns = column_names[top_k_indices]

    # Create result DataFrame
    result = pd.DataFrame(
        index=df.index,
        data={f"top_{i+1}_column": top_k_columns[:, i] for i in range(k)},
    )

    # Add values
    for i in range(k):
        result[f"top_{i+1}_value"] = top_k_values[:, i]

    # Sort columns to group columns and values together
    result = result.reindex(sorted(result.columns), axis=1)

    return result


def calculate_current_weights(portfolio_df: pd.DataFrame):
    """
    Calculate the current weights of each asset in the portfolio.

    Parameters
    ----------
    portfolio_df : pd.DataFrame
        A DataFrame containing at least 'Last Price' and 'shares' columns.

    Returns
    -------
    pd.DataFrame
        The input DataFrame with an additional 'Current Weight' column.
    """
    if "last_price" not in portfolio_df.columns or "shares" not in portfolio_df.columns:
        raise ValueError(
            "The DataFrame must contain 'last_price' and 'shares' columns."
        )

    # Calculate the market value of each asset
    portfolio_df["mkt_value"] = portfolio_df["Price"] * portfolio_df["shares"]
    # Calculate the total market value of the portfolio
    total_market_value = portfolio_df["mkt_value"].sum()
    # Calculate the current weight of each asset
    portfolio_df["cur_weight"] = portfolio_df["mkt_value"] / total_market_value
    # Drop the 'Market Value' column if not needed
    portfolio_df.drop(columns=["mkt_value"], inplace=True)

    return portfolio_df


def generate_combinations(elements, r=None):
    """
    Generate all combinations of the unique existing elements in a tuple.

    Parameters
    ----------
    elements : list
        A list of elements from which to generate combinations.
    r : int, optional
        The number of desired elements in each combination. If None, generate all possible combinations.

    Returns
    -------
    tuple of tuples
        A tuple containing tuples of all possible combinations of the unique elements.
    """
    unique_elements = set(elements)
    if r is None:
        all_combinations = []
        for i in range(1, len(unique_elements) + 1):
            all_combinations.extend(combinations(unique_elements, i))
        return all_combinations
    else:
        return tuple(combinations(unique_elements, r))


def allocate_cash(
    prices: ArrayLike | pd.DataFrame,
    base_shares: ArrayLike | pd.Series | None = None,
    base_weights: ArrayLike | pd.Series = None,
    investment_amount: float | None = None,
    risk_measure: RiskMeasure | None = None,
    objective: ObjectiveFunction = None,
    max_assets: int = None,
):
    """
    Allocate the amount of cash that maximizes the majority of portfolio measures given frozen base shares

    Parameters
    ----------
    base_shares : np.ndarray
        _description_
    last_prices : np.ndarray
        _description_
    """

    # do a forward fill in order to propagate the last available price as the last one
    last_prices = prices.tail(10).ffill().iloc[-1, :]
    returns = prices.pct_change().dropna()

    if base_weights is not None and investment_amount is not None:
        # Calculate the number of shares based on weights and market value
        target_values = base_weights * investment_amount
        target_shares = np.floor(target_values / last_prices).astype(int)
    elif base_shares is not None:
        # Use the provided base shares
        target_shares = base_shares
    else:
        raise ValueError(
            "Either base_weights and ptf_mkt_value or base_shares must be provided."
        )

    if objective is None:
        objective = ObjectiveFunction.MAXIMIZE_RETURN
    if risk_measure is None:
        risk_measure = RiskMeasure.STANDARD_DEVIATION

    asset_names = prices.columns.tolist()
    # Calculate the total market value of the target shares
    total_market_value = (last_prices * target_shares).sum()
    final_total_market_value = total_market_value + investment_amount

    # Compute the minimum weights for each asset
    min_weights = (last_prices * target_shares) / final_total_market_value

    risk_measures = list(RiskMeasure)
    objectives = list(ObjectiveFunction)

    old_weights = last_prices * target_shares / total_market_value
    measures_by_isin = {}
    for new_asset in asset_names:
        new_target_shares = target_shares.copy(deep=True)
        max_num_shares = int(np.floor(investment_amount / last_prices.loc[new_asset]))
        new_target_shares[new_asset] += max_num_shares
        new_weights = last_prices * new_target_shares / final_total_market_value
        measures_by_isin[new_asset] = Portfolio(
            X=returns, weights=new_weights
        ).measures_df

    variations = pd.concat(
        [measures_by_isin[t]["measures"].rename(t) for t in asset_names], axis=1
    )
    measures_sign = {
        "annualized_mean": 1,
        "annualized_variance": -1,
        "annualized_semi_variance": -1,
        "annualized_standard_deviation": -1,
        "annualized_semi_deviation": -1,
        "mean_absolute_deviation": -1,
        "cvar": -1,
        "cdar": -1,
        "max_drawdown": -1,
        "edar": -1,
        "sharpe_ratio": 1,
        "annualized_sharpe_ratio": 1,
        "sortino_ratio": 1,
        "annualized_sortino_ratio": 1,
        "mean_absolute_deviation_ratio": 1,
        "first_lower_partial_moment_ratio": 1,
        "value_at_risk_ratio": 1,
        "cvar_ratio": 1,
        "entropic_risk_measure_ratio": 1,
        "evar_ratio": 1,
        "worst_realization_ratio": 1,
        "drawdown_at_risk_ratio": 1,
        "cdar_ratio": 1,
        "calmar_ratio": 1,
        "average_drawdown_ratio": 1,
        "edar_ratio": 1,
        "ulcer_index_ratio": 1,
        "gini_mean_difference_ratio": 1,
    }
    positive_variations = variations.loc[
        [k for k, v in measures_sign.items() if v > 0], :
    ]
    negative_variations = variations.loc[
        [k for k, v in measures_sign.items() if v < -0], :
    ]
    metrics = pd.concat(
            [
                get_topk_columns(positive_variations, k=5, sign=1),
                get_topk_columns(negative_variations, k=5, sign=-1),
            ],
            axis=0,
        )
    outcomes = pd.Series(
        metrics
        .filter(like="column")
        .values.ravel()
    ).value_counts()
    
    return metrics
