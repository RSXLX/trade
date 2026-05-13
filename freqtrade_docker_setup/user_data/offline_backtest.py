import sys

from freqtrade.exchange.binance import Binance
from freqtrade.main import main
from freqtrade.resolvers import exchange_resolver


class OfflineBinance(Binance):
    def __init__(self, config, *, exchange_config=None, validate=True, load_leverage_tiers=False):
        super().__init__(
            config,
            validate=False,
            exchange_config=exchange_config,
            load_leverage_tiers=False,
        )
        self._markets = self._build_static_markets(config)
        self._api.markets = self._markets
        self._api_async.markets = self._markets
        self._api.set_markets(self._markets)
        self._api_async.set_markets(self._markets)
        self._leverage_tiers = self._build_static_leverage_tiers()

    def _build_static_markets(self, config):
        markets = {}
        for pair in config.get("exchange", {}).get("pair_whitelist", []):
            base = pair.split("/")[0]
            markets[pair] = {
                "id": pair.replace("/", "").replace(":USDT", ""),
                "symbol": pair,
                "base": base,
                "quote": "USDT",
                "settle": "USDT",
                "type": "swap",
                "spot": False,
                "swap": True,
                "future": False,
                "linear": True,
                "inverse": False,
                "active": True,
                "contract": True,
                "contractSize": 1.0,
                "precision": {"amount": 0.001, "price": 0.000001},
                "limits": {
                    "amount": {"min": 0.001, "max": None},
                    "price": {"min": 0.000001, "max": None},
                    "cost": {"min": 5, "max": None},
                    "leverage": {"min": 1, "max": 125},
                },
            }
        return markets

    def _build_static_leverage_tiers(self):
        return {
            pair: [
                {
                    "tier": 1,
                    "currency": "USDT",
                    "minNotional": 0,
                    "maxNotional": 1_000_000_000,
                    "maintenanceMarginRate": 0.004,
                    "maintAmt": 0,
                    "maxLeverage": 125,
                }
            ]
            for pair in self._markets
        }

    def reload_markets(self, force=False, *, load_leverage_tiers=True):
        if not getattr(self, "_markets", None):
            self._markets = self._build_static_markets(self._config)
        return None

    def fill_leverage_tiers(self):
        self._leverage_tiers = self._build_static_leverage_tiers()
        return None

    def exchange_has(self, endpoint: str, *args, **kwargs):
        if endpoint in {"fetchMarkets", "fetchCurrencies", "fetchFundingHistory"}:
            return False
        return super().exchange_has(endpoint)


def load_offline_exchange(config, *, exchange_config=None, validate=True, load_leverage_tiers=False):
    return OfflineBinance(
        config,
        exchange_config=exchange_config,
        validate=False,
        load_leverage_tiers=False,
    )


exchange_resolver.ExchangeResolver.load_exchange = staticmethod(load_offline_exchange)

if __name__ == "__main__":
    main(["backtesting", *sys.argv[1:]])
