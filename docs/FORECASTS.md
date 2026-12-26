# Market outlook for Windows · v4.3

The Windows launcher opens [NSE Direct](NSE-DIRECT.md) for educational estimates. This uses a fixed formula with delayed quotes and daily closes. Its inputs, checks and limits are in the [public feed guide](NSE-DIRECT.md#direction-estimates). It does not use the historical comparison model described below. Choose another supported feed or Demo for that model.

For a free FYERS Standard data connection with a personal broker account, [follow the FYERS guide](FYERS.md). For authorized local files or licensed snapshots without Upstox, use [the NSE setup guide](NSE.md). Open **Connections** and choose **Connect folder** for a local export or **Connect SFTP** for licensed CM01 snapshots. Both require history to calculate forecasts. They infer activity from feed timestamps. The forecast dashboard cannot place orders or change paper balances.

## Optional Upstox setup · Connections → Start console login

1. In Windows Explorer, extract all files to a new writable directory. Run **Check-Windows.cmd** first. This test operates on fictional data without connecting to a broker. If it fails, keep the previous version intact.
2. Try **Start-Forecast-Demo.cmd** to see the same display using a fixed fictional session. Search for DEMO to switch between examples. The offline view never changes into a live connection.
3. For live use, review [Upstox personal data permissions](https://upstox.com/developer/api-documentation/api-usage-policy/) and follow the provider's [Analytics Token instructions](https://upstox.com/developer/api-documentation/analytics-token/). Run **Start-Upstox-Forecasts.cmd**. Type H to open [Developer Apps](https://account.upstox.com/developer/apps) and select Analytics. Copy the full token. In the console, type YES. Enter the token at the hidden prompt on your own PC. No characters appear while typing. Never send it in chat or put it in a file. The launcher sends it only to the Upstox API and checks exchange access before opening a dashboard. Press Enter to use it for this session. Type SAVE only on a trusted personal PC to enable automatic connection using the current Windows profile. The encrypted copy is stored under %LOCALAPPDATA%/CyberInvestors/outlook/upstox.dpapi. Other applications running as the same Windows user may also be able to decrypt it. Close active sessions and run **Forget-Upstox.cmd** to remove this local copy. Revocation at Upstox is separate.
4. Keep the terminal open. If the browser stays closed, open the full local address from the terminal on this PC. Anyone with this address can use the local session. Keep it private. Use Ctrl+C to stop the server.
5. Select NIFTY 50 or BANK NIFTY, or enter a trading symbol such as INFY and choose a matching NSE result. Check the company and ISIN. The two indices stay pinned. A new equity replaces the previous equity tab. A lookup by symbol can return up to 30 matches. A valid NSE equity key or ISIN also works directly. Verify the identifier before using it.
6. **Search** uses Upstox instrument search for text queries. **Search NSE list** downloads the Upstox NSE directory into memory and searches it locally. The directory host receives no Analytics Token. If the search API is unavailable for your account, restart and try the list or enter an ISIN directly. You still need market data permissions for forecasts.

Use prices and exports for your own permitted research only. The app stores a local session identifier in the current browser tab. The provider token stays outside the browser. Forecasts default to session memory. Folder and CM01 inputs may persist locally. **Save snapshot** exports the selected estimate, identifiers, dates, input fingerprints, percentages and comparisons to a private JSON file. It excludes the chart series and credentials. The app retains the first estimate for a reference time while that instrument remains cached during the session. Use [the optional journal](NSE.md#save-and-score-estimates) to keep forecasts across sessions.

## What each estimate means

| Horizon | Reference | Target and flat range |
| --- | --- | --- |
| 5 or 15 minutes | Last completed one-minute close | Close 5 or 15 minutes later in the same regular session. Changes within ±0.05% count as flat. |
| 1, 2 or 3 months | Dated daily close, or provisional price during trading | First available close on or after the calendar anniversary. Changes within ±0.5% count as flat. Month-end dates clamp to the last day of the target month. |

Rise, flat and fall are estimated frequencies rounded to total 100%. Mixed means the two largest percentages differ by less than five points. A selected row shows the reference and target in Indian time and a historical comparison. Intraday estimates are measured from the displayed closed candle. Part of the horizon may already have elapsed when the result arrives. Monthly estimates during trading use the newest closed minute as a provisional daily close. The historical comparisons for months use completed days only.

During normal operation the visible browser checks every 15 seconds and requests up to three instruments. Forecasts change on new closed minutes. The Upstox V3 price stream is separate from this polling. During the regular session the app subscribes to last-price updates for visible instruments. The page reads current prices from the local service once per second. The live banner shows the trade or feed time. The price change uses the provider's previous close. A closed-candle forecast may have a different reference price. Pausing or hiding the page can stop updates. Returning requests fresh data. If the page loses its connection or an estimate expires, refresh after checking the console. Orders, derivatives, options, dividends, trade costs, news and company fundamentals are outside the model.

### Optional Upstox connection checks and recovery

**Check-Connection.cmd** checks the Upstox public instrument file, both index identifiers and the NSE cash-segment listing. It sends no credentials and does not demonstrate access to private market APIs. The separately authenticated launcher verifies exchange status. A closed session can still yield daily research.

The browser displays a live price only while a newer-than-ten-second update is available. Equity prices require a trade timestamp. An index without a trade timestamp uses the feed timestamp. Stale quotes disappear and the dashboard can continue displaying separately dated candle results. A temporary socket failure triggers a reconnect with a new one-use address. Retries back off to once per minute. If access is denied or the account is rate limited, the session stops. Close the app, check access and relaunch. The broker token and socket authorization address never go to the browser. Close the terminal when finished.

The service uses [WebSocket authorization](https://upstox.com/developer/api-documentation/get-market-data-feed-authorize-v3/) and [Market Data Feed V3](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/). A network that blocks secure WebSockets may allow the public directory or ordinary HTTPS requests while preventing streaming.

### When a row is unavailable

- The Upstox route requires an open session from the exchange. NSE folder and CM01 routes check for fresh input instead. The app also enforces a regular 09:15–15:30 IST window, so special sessions may be unavailable. A minute forecast requires 15 consecutive completed prices, typically from 09:30 IST, and a target within the session. A quote older than 75 seconds cannot anchor a new minute estimate. A missing minute, a large jump or conflicting closed references may pause estimates.
- The provider must supply enough usable history. Upstox mode asks for up to 28 calendar days of preceding one-minute bars and roughly five years of daily prices. New listings and thinly traded securities may have insufficient observations. A latest daily close older than seven days is withheld. After the session the daily close can lag publication. Always check its date.
- If the provider refuses access or reports a request limit, the live session stops. Close it, check the account permissions, limits and PC date/time, then relaunch. There is no automatic substitution of demo prices. Diagnostics stay separate from personal forecasts.

## Model and evidence

The price model compares recent returns and volatility with earlier observations of the same instrument. Its three disjoint return windows end at 1, 5 and 14 minutes back for intraday estimates or 5, 20 and 60 sessions back for monthly estimates. It rescales distances using the variance of earlier features and considers time of day for intraday matches. It blends at most 100 non-overlapping minute examples or 32 monthly examples with a smoothed historical prior. The prior has weight 12 for minutes and up to 12 for months. Minute models need 500 eligible examples across at least five dates and 30 comparable periods. Monthly models need 160 eligible examples and six comparable periods. Daily windows require 61 observations. Large unreviewed jumps and long gaps interrupt the series. See [manual split handling](NSE.md#review-price-discontinuities).

The dashboard shows the median change among selected cases. Lower log loss and lower multiclass Brier score indicate better historical probability estimates. Reliability bins compare average confidence with how often the most likely class occurred. A small sample can easily be misleading.

For the historical check, the program takes up to 20 intraday or 32 monthly non-overlapping targets from the most recent 35% of eligible cases. At each origin the predictor and baseline use only outcomes that ended earlier. The comparison counts the leading class even when the screen says Mixed. The baseline chooses the most common past direction. These checks use overlapping training histories, limited samples and data as currently supplied. They do not reconstruct publication delays or prove future performance. The estimates are uncalibrated.

### Archived monthly comparison

The offline check used 20 equities from the project's pinned historical archive, with daily inputs from January 2018 through December 2020. Each of the 20 equities produced a report for each horizon. The table counts past class matches within those reports. No subsequent return for the latest displayed forecast was used. The original retired 2021 study is separate. No archived prices are bundled.

| Horizon | Model matched | Historical-frequency baseline matched |
| --- | ---: | ---: |
| 1 month | 131 of 216 | 123 of 216 |
| 2 months | 65 of 116 | 68 of 116 |
| 3 months | 36 of 53 | 36 of 53 |

The model beat the baseline at one month, trailed at two and tied at three. This fixed sample is affected by selection bias and correlated observations. There is no measured live advantage. The two minute horizons and both index paths were exercised with synthetic responses. Their live accuracy remains unknown.

### What was verified locally

The packaged Windows sources were tested in a Linux environment. The tests cover candle parsing, monthly calendar boundaries, incomplete history, future-label exclusion, comparison samples, stale prices, market closure, closed-minute fallback, authorization failures, instrument selection, and private JSON exports. The public directory was checked over HTTPS. A private local TLS WebSocket test exercised binary subscription, reconnection, replayed updates and expiry with synthetic prices. The PC self-check exercises the decoder and the dashboard locally. It also tests Windows profile encryption on a disposable value. The authenticated Upstox connection, native Windows runtime and continuous exchange-session operation still need verification on the target PC.

Provider interface references include [instrument search](https://upstox.com/developer/api-documentation/instrument-search/), [instrument directory](https://upstox.com/developer/api-documentation/instruments/), [market status](https://upstox.com/developer/api-documentation/get-market-status/), [V3 historical candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/), [intraday candles](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/) and [one-minute OHLC quotes](https://upstox.com/developer/api-documentation/get-market-quote-ohlc-v3/).
