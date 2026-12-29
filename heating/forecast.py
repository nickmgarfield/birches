"""24-hour-ahead electricity forecast from weather plus recent meter history."""

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from heating.data import HISTORY, WEATHER


def fit_predict(train, target, use_history=True, quantile=None):
    """Trains on past hours and predicts the electricity use of others.

    Args:
        train (pd.DataFrame): Rows of data.features to learn from.
        target (pd.DataFrame): Rows of data.features to predict.
        use_history (bool): Whether to use past electricity use besides weather and time.
        quantile (float | None): Quantile to predict, from 0 to 1. None predicts the average.

    Returns:
        np.ndarray: Electricity use in each target hour, in kWh.
    """
    cols = WEATHER + (HISTORY if use_history else [])
    train = train[train["kwh"].notna()]
    # Equipment and habits change, so recent data counts more (1-year half-life).
    age = (train.index[-1] - train.index).days.to_numpy()
    loss = {} if quantile is None else {"loss": "quantile", "quantile": quantile}
    m = HistGradientBoostingRegressor(
        max_iter=250, learning_rate=0.03, min_samples_leaf=80, l2_regularization=5, random_state=0, **loss
    )
    m.fit(train[cols], train["kwh"], sample_weight=0.5 ** (age / 365))
    return np.clip(m.predict(target[cols]), 0, None)
