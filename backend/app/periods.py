"""Named periods relative to AS_OF_DATE, shared by the data generator, prompts and checks."""

from datetime import date

import pandas as pd

from app import config


def data_months() -> list[str]:
    """All months with data, from DATA_START_MONTH to the AS_OF_DATE month, as 'YYYY-MM'."""
    end = config.AS_OF_DATE.strftime("%Y-%m")
    return list(pd.period_range(config.DATA_START_MONTH, end, freq="M").strftime("%Y-%m"))


def last_full_quarter(as_of: date | None = None) -> tuple[str, list[str]]:
    """The quarter before the one containing as_of, e.g. 2026-11-30 -> ('2026-Q3', [Jul, Aug, Sep])."""
    as_of = as_of or config.AS_OF_DATE
    quarter = (as_of.month - 1) // 3 + 1
    year, quarter = (as_of.year, quarter - 1) if quarter > 1 else (as_of.year - 1, 4)
    first = 3 * (quarter - 1) + 1
    return f"{year}-Q{quarter}", [f"{year}-{m:02d}" for m in range(first, first + 3)]


def last_n_months(n: int = 6) -> list[str]:
    """The last n months of data, e.g. 6 -> ['2026-06', ..., '2026-11']."""
    return data_months()[-n:]
