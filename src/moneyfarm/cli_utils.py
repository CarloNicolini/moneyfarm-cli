from pathlib import Path
from typing import List, Tuple

import pandas as pd


def parse_isin_input(isin_input: str) -> Tuple[List[str], str]:
    """
    Parse ISIN input which can be:
    - Single ISIN
    - Comma-separated ISINs
    - Path to CSV/Excel file containing ISINs

    Returns:
        Tuple[List[str], str]: (list of ISINs, source description)
    """
    # Check if it's a file path
    path = Path(isin_input)
    if path.exists() and path.suffix.lower() in [".csv", ".xlsx", ".xls",".txt"]:
        return load_isins_from_file(path)

    # Check if it's a comma-separated list
    if "," in isin_input:
        isins = list(set([isin.strip() for isin in isin_input.split(",") if isin.strip()]))
        return isins, "comma-separated list"

    # Single ISIN
    return [isin_input], "single ISIN"


def load_isins_from_file(file_path: Path) -> Tuple[List[str], str]:
    """
    Load ISINs from a CSV or Excel file.

    Returns:
        Tuple[List[str], str]: (list of ISINs, source description)
    """
    try:
        # Read the file
        if file_path.suffix.lower() == ".csv":
            df = pd.read_csv(file_path)
        elif file_path.suffix.lower() == ".txt":
            df = pd.Series(file_path.read_text().split(),name="ISIN").to_frame()
        else:
            df = pd.read_excel(file_path)

        # Validate ISIN column presence
        if "ISIN" not in df.columns:
            raise ValueError("File must contain an 'ISIN' column")

        # Extract unique, non-null ISINs
        isins = df["ISIN"].dropna().unique().tolist()

        if not isins:
            raise ValueError("No valid ISINs found in file")

        return isins, f"file {file_path.name}"

    except Exception as e:
        raise ValueError(f"Error reading file: {str(e)}")


def validate_isins(isins: List[str]) -> List[str]:
    """
    Validate ISIN format and return only valid ones.

    Returns:
        List[str]: List of valid ISINs
    """
    valid_isins = []
    for isin in isins:
        # Basic ISIN format validation (12 characters, alphanumeric)
        if len(isin) == 12 and isin.isalnum():
            valid_isins.append(isin)
    return valid_isins
