# NSE Direct for Windows

**Use this view for personal information and learning.** A working internet connection is sufficient. The desktop client talks to [NSE’s official public MCP service](https://www.nseindia.in/nse-mcp) by HTTPS. It needs no broker account, subscription, API key, AI assistant or cloud login. It does not automate website pages.

## Quick start

1. Extract the entire Windows ZIP into a new folder. Run **Check-Windows.cmd** for the offline check. Optionally run **Check-NSE.cmd** to test real connectivity. The latter contacts both NSE servers and prints exchange dates, row counts and estimate availability for two indices and RELIANCE. A previous-session label can be correct.
2. Open **Start-CyberInvestors.cmd**. Keep the console open. Look for **NSE Direct** by the source selector. Both Nifty 50 and Bank Nifty stay pinned. From a different source choose **Connections → Connect to NSE**.
3. Use **Ctrl+K** to search an NSE symbol such as RELIANCE or SBIN. Select a match to open it. The star adds or removes the symbol from your local list of up to ten equities. A manual lookup still requires an exact, verified exchange response.
4. Read the IST date and time beside the price. Use the chart button to toggle between candles and closing prices. Click a row in **Direction estimates** for the exact reference and target. **Forecasts** opens the comparison, timing and table of completed sessions. **Refresh** checks again, subject to short caching and any exchange limits.
5. Close the window and press Ctrl+C in the console to stop. For offline use run **Start-Demo.cmd**. Its values are fictional.

## How to read the screen

- The headline uses the latest reported trade for an equity or published value for an index. The change uses the previous close. The equity trade can differ from the official end-of-day close. Missing quotes can fall back to a clearly dated daily close. Missing data never triggers simulated prices.
- NSE describes intraday quotes as normally delayed by 1–3 minutes. Actual age can be greater due to publication, liquidity, polling, network delay or outages. Look at **exchange time**. Arrival on your PC and server refresh time do not establish price freshness. This service has no tick stream or order book.
- The visible market view requests updates once per minute during the regular weekday window of 09:15–15:30 IST and once after leaving it. The time window is a scheduling aid. It does not verify trading holidays, special sessions or halts. After hours, use Refresh. The app suppresses automatic polling while hidden. A repeated request may reuse a quote for 58 seconds and daily history or search results for 15 minutes.
- An earlier trading date is marked **Previous session**. During regular hours, same-day quotes older than five minutes are marked **Stale**. After the regular window, look for **Session ended**. Check the date even when the connection succeeds. The app rejects unverified future times.
- The three-month chart uses completed daily open, high, low and close values. It omits today's candle until at least 15:35 IST and publication. First and last refer to the visible closing prices. High and low cover the full daily ranges. The EMA, SMA and RSI use daily closes. Past prices are shown as supplied and may reflect corporate actions. The chart does not predict direction.
- The supported set is NSE cash equities in the EQ series with data available from NSE, plus Nifty 50 and Nifty Bank. Symbol changes, unavailable history or other series can limit results. This view excludes derivatives.

## Direction estimates

The terminal calculates a directional guess for personal learning using a fixed rule. No AI or algorithm is trained or adjusted on the public feed. It uses only information available when the estimate is first displayed. There is no confidence percentage.

| Horizon | Required observations | Target |
| --- | --- | --- |
| 5 minutes | At least 3 distinct quotes spanning 3 minutes | Last exchange time plus 5 minutes |
| 15 minutes | At least 4 distinct quotes spanning 6 minutes | Last exchange time plus 15 minutes |
| 1 month | 16 completed daily closes | One calendar month from the final close |
| 2 months | 31 completed daily closes | Two calendar months from the final close |
| 3 months | 46 completed daily closes | Three calendar months from the final close |

**Timing matters.** A 10:00 quote seen at 10:02 has a 10:05 target for the five-minute row. Only three minutes remain. The quote is delayed. Intraday accuracy is unverified. Leave the window visible on Overview, Forecasts or Watchlist. The active symbol and saved list can accumulate observations while open. An initial estimate can take longer than 3 or 6 minutes. The service offers snapshots, so a closed market cannot supply prior minute bars. Refreshing rapidly does not create more samples.

The minute windows start at the latest available quote at or before the lookback boundary. Quote age must be below 180 seconds. No minute target may be later than 15:30 IST. The terminal ignores repeated times, drops a window when a timestamp is revised, and resets after a gap longer than 150 seconds, a price step above 10% or a new session. A missing or stale quote suppresses minute estimates even if the chart still has daily history. Quote labels and estimate cutoffs differ. An estimate can expire before a quote is marked stale.

Monthly targets use the first session close on or after the indicated calendar date. Dates beyond the end of a month roll back to its last calendar day. Daily inputs pause on a gap longer than seven days, a single price step above 25% or a latest close older than five calendar days. Smaller corporate actions can distort a result. Targets refer to price movement only, before costs or dividends.

**Calculation.** Compare the last price with the first price in the window and with the midpoint price. Use the nearest interior time for snapshots and the middle entry for daily data, choosing the later middle entry for even counts. Average both trailing percentage changes equally. Positive gives Rise, negative gives Fall and a numerical tie gives Flat. Small move means the absolute average is below 0.05% intraday or 0.5% monthly. Mixed trend means the two changes have opposite signs. This is a momentum hypothesis. The score describes past price movement. No target return or probability is implied. The first calculation for the current reference in the in-memory instrument cache is retained. Conflicting updates can suppress it.

### Historical comparison

The rule underperformed always predicting Rise in each monthly test. No trading advantage was demonstrated.

| Months | Correct signs | Always Rise | Skipped windows |
| --- | --- | --- | --- |
| 1 | 331 of 635 (52.1%) | 359 of 635 (56.5%) | 5 |
| 2 | 137 of 318 (43.1%) | 191 of 318 (60.1%) | 2 |
| 3 | 101 of 217 (46.5%) | 125 of 217 (57.6%) | 3 |

The optional check in `checks/public_history.py` uses the project's separate pre-2021 archive and 20 selected equities, with outcomes from 2018–2020. No exchange data is distributed. For each instrument and horizon it starts after 46 closes, passes only history available at each reference, and steps to the first observed session on or after the anniversary. It skips ineligible windows and targets more than seven days late. Only non-overlapping intervals within a symbol and horizon are counted. These are descriptive checks on a selected sample. Stock outcomes can be correlated, corporate actions can affect unadjusted prices and the archive has selection bias. The test does not measure index performance or intraday accuracy. No future accuracy is established.

## Data boundaries

The local backend sends only the required protocol metadata, queries and instrument parameters to the public market and history paths at `https://mcp.nseindia.in/cmmkt/mcp` and `https://mcp.nseindia.in/bhavcopy/cm/mcp`. Requests use standard TLS verification. The public connector sends no broker or account credentials. Only watchlist identifiers are saved in workstation settings. The connector keeps price responses in temporary memory and clears its cache on disconnect. No exchange prices are bundled with the software.

Read [NSE's terms and disclaimer](https://www.nseindia.in/nse-mcp) before use. This independent app has no NSE endorsement. Public data is for noncommercial informational use. Do not redistribute it, use it for real-time trading or investment advice, or train or fine-tune models on it. The desktop uses only fixed arithmetic for these educational directions. The public connector cannot submit orders, train models, save a forecast journal or populate a paper account. Other [forecast sources](FORECASTS.md) remain available separately under their own terms. Paper trading uses simulation only.

## Troubleshooting

- **No price or only a chart** — Run Check-NSE.cmd. The market and history servers can be unavailable independently. Check your internet connection, automatic PC clock and HTTPS access to the host above. Keep certificate validation enabled. If a new connection takes a while, wait for the check to finish.
- **Rate limit** — Wait as requested by the service before retrying. Closing extra windows reduces repeated requests. A failed lookup may stay cached for 20 seconds.
- **Symbol unavailable** — Try the exact current NSE equity symbol. Verify the EQ series. The app checks the instrument identity returned with each response.
- **Old quote** — Confirm the session date. Markets may be closed. Refresh during the next regular session and compare the exchange time again. Avoid treating the delay label as an assurance of price age.
