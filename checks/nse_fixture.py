"""Only for the isolated browser test. All values are synthetic."""

from datetime import datetime, timedelta

from nifds.connectors.nse_public import IST, Endpoint, Unavailable

NOW = datetime(2026, 1, 14, 10, 0, tzinfo=IST)


def synthetic(self, name, **args):
    sym = args.get("symbol")
    idx = args.get("indexName")
    if name == "search_symbols":
        return dict(results=[dict(symbol=args["query"])])
    if sym == "MISSING":
        raise Unavailable("Test service offline")
    if name == "cm_get_index_quote":
        return dict(
            updatedAt=NOW.isoformat(),
            index=dict(
                indexName=idx,
                timeVal="13-Jan-2026 15:30",
                last=222,
                previousClose=200,
                open=202,
                high=223,
                low=198,
                yearHigh=250,
                yearLow=120,
            ),
        )
    if name == "cm_get_stock_quote":
        return dict(
            stock=dict(
                symbol=sym,
                series="EQ",
                latestTimestamp="2026-01-14 09:58:00",
                lastTradedPrice=123,
                preClosePrice=125,
                openPrice=121,
                highPrice=129,
                lowPrice=120,
                volume=18000,
            )
        )
    ident = dict(indexName=idx) if idx else dict(symbol=sym, series="EQ")
    days = [NOW.date() - timedelta(days=i) for i in range(1, 38)]
    return dict(
        index=idx,
        symbol=sym,
        data=[
            dict(**ident, date=d.isoformat(), open=122, high=131, low=110, close=125)
            for d in days
            if d.weekday() < 5
        ],
    )


if __name__ == "__main__":
    from apps.terminal.__main__ import main

    Endpoint.call = synthetic
    main()
