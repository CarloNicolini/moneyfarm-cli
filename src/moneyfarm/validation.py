

import pandas as pd


from pathlib import Path
from typing import List


class FileValidationError(Exception):
    """Custom exception for file validation errors."""
    pass


def load_and_validate_file(file_path: Path) -> List[str]:
    """
    Load and validate input file containing ISIN codes.

    Args:
        file_path: Path to the input file (.csv or .xlsx)

    Returns:
        List of ISIN codes

    Raises:
        FileValidationError: If file format or content is invalid
    """
    # Validate file extension
    if file_path.suffix.lower() not in [".csv", ".xlsx"]:
        raise FileValidationError(
            f"Unsupported file format: {file_path.suffix}. Only .csv and .xlsx files are supported."
        )

    try:
        # Load file based on extension
        if file_path.suffix.lower() == ".csv":
            df = pd.read_csv(file_path)
        else:  # .xlsx
            df = pd.read_excel(file_path)

        # Validate ISIN column exists
        if "ISIN" not in df.columns:
            raise FileValidationError(
                "File must contain a column named 'ISIN'. "
                f"Found columns: {', '.join(df.columns)}"
            )

        # Clean and validate ISIN values
        isin_codes = df["ISIN"].dropna().unique().tolist()

        if not isin_codes:
            raise FileValidationError("No valid ISIN codes found in the file")

        return isin_codes

    except pd.errors.EmptyDataError:
        raise FileValidationError("The file is empty")
    except pd.errors.ParserError as e:
        raise FileValidationError(f"Error parsing file: {str(e)}")
    except Exception as e:
        raise FileValidationError(f"Unexpected error reading file: {str(e)}")