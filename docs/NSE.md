# NSE connections for CyberInvestors 4.3

Extract the whole Windows x64 ZIP into a new folder, run **Check-Windows.cmd** and keep the console open while using the dashboard. No option in this table reads an Upstox token or sends a request to Upstox. You need an authorized source of market prices. The ZIP contains no subscription, credentials or market history.

| What you have | What to open | What supplies prices |
| --- | --- | --- |
| Only an internet connection | **Start-CyberInvestors.cmd** | [NSE Direct](NSE-DIRECT.md) displays delayed quotes, daily charts and fixed-rule educational estimates |
| A personal FYERS trading and demat account | **Connections → FYERS Standard** | [Free API plan](FYERS.md) with daily login, streaming and historical bars |
| An existing authorized feed that exports files | **Start-Live-Forecasts.cmd** or **Connections → Connect folder** | Your exporter updates feed.csv or a local CM01 tree |
| An NSE Data & Analytics one-minute CM subscription | **Start-NSE-SFTP.cmd** or **Connections → Connect SFTP** | The NSE NIBIS service supplies one-minute snapshots via SFTP |
| No internet | **Start-Forecast-Demo.cmd** or **Connections → Use demo feed** | A fixed fictional example for checking the interface offline |

NIFTY 50 and BANK NIFTY stay pinned. Search for an equity by its NSE symbol. CM01 coverage is limited to EQ listings mapped by the security master and the two indices. Other series, options, futures, special sessions and live orders are outside this connector. The page runs only on this PC. Keep its address private and stop it with Ctrl+C.

## Use a local export

1. Open **Open-NSE-Folder.cmd**. The default folder is `%LOCALAPPDATA%\CyberInvestors\NSE`. It is separate from your program files. A blank NSE-template.csv shows the required header.
2. Configure your existing data exporter to write **feed.csv** there. It needs to supply actual prices and timestamps automatically. For training, export prior sessions into **history.csv**. Use UTF-8 with comma separators and a decimal point. Save each complete update to a temporary filename in the folder and rename it over the destination so readers see a complete file.
3. Open **Start-Live-Forecasts.cmd**. Check the time on each instrument and the messages below **Connect a data source**. The app checks for new files about once per second. It makes no outgoing connection in folder mode.

The following rows illustrate the syntax with fictional prices. Their dates are fixed and cannot generate live results.

**feed.csv**

```csv
symbol,interval,timestamp,close
NIFTY50,1m,2026-01-14T11:45:00+05:30,25001.25
BANKNIFTY,1m,2026-01-14T11:45:00+05:30,51003.55
SAMPLE,1m,2026-01-14T11:45:00+05:30,123.40
SAMPLE,tick,2026-01-14T11:45:06+05:30,123.50
```

**history.csv**

```csv
symbol,interval,timestamp,close
SAMPLE,1m,2026-01-13T15:29:00+05:30,122.40
SAMPLE,1m,2026-01-13T15:30:00+05:30,122.45
SAMPLE,1d,2026-01-13,122.35
NIFTY50,1d,2026-01-13,24999.45
BANKNIFTY,1d,2026-01-13,50997.10
```

- **1m** uses the end time of a completed minute, with the time zone included. A bar covering 09:15 to 09:16 has timestamp 09:16 IST. If your source uses the start time, add one minute after it closes. Send current minutes through feed.csv and earlier sessions through history.csv. Keep at least the most recent 15 bars in a rolling file to resume immediately after a restart. A single new bar per update also works while the app stays open. Deleting feed.csv clears its session bars.
- **tick** is optional and updates only the quote banner. Use a genuine timestamp for the trade. Quotes expire at ten seconds. Trades alone do not create candles.
- **1d** uses the trading date and official final close. Update history.csv after each trading day. The app accepts today's close from 15:35 IST onwards. A final daily price may differ from the last one-minute close.
- The symbols NIFTY50 and BANKNIFTY represent the indices. Use a consistent symbol and price basis throughout each series. Do not combine different listings, reuse a symbol across issuers or mix adjusted and unadjusted prices.
- Malformed rows, missing time zones, future timestamps, conflicting duplicates and invalid prices block the affected input. The limits are 16 MiB for feed.csv and 128 MiB for history.csv. Filter to the symbols you use. Keep your PC clock synchronized. Data provenance and accuracy depend on your provider.

## Use the direct NSE subscription

The [NSE subscription page](https://www.nseindia.com/static/market-data/real-time-data-subscription) describes the paid snapshot service. The connector follows [CM specification 1.36 of 7 December 2026](https://nsearchives.nseindia.in/web/mediaattachment/2026-12/Snapshot_MDR_RT_CM_v1.36_20261204110040.pdf), sections 2 through 6 and 8. It targets **CM01**, the one-minute cash market product. It does not use public web pages, the delayed product, a five-minute subscription or the exchange tick-by-tick multicast.

1. Confirm that NSE Data & Analytics has enabled CM01, registered the outgoing public static IP and accepted your SSH public key. Obtain the assigned username and server fingerprints directly from NSE. Keep the private key on your PC.
2. Enable the Windows OpenSSH Client if needed. Use a standard OpenSSH identity or load the registered key in your Windows SSH agent. Verify the server fingerprint with NSE before trusting it. To check the connection in PowerShell, replace USER with your assigned username and run `sftp -F none -P 6010 USER@snapshotsftp1.nseindia.com`. Only accept a verified matching key. At the SFTP prompt check `ls /CM01` and then use `bye`. If you use the second endpoint, verify it separately.
3. Run **Start-NSE-SFTP.cmd**. Type the assigned username only. The app calls Windows OpenSSH in batch mode with strict host verification. It cannot accept passwords, a private key or an interactive passphrase. If your key has a passphrase, load it in the agent first. No SSH configuration file is read. The alternate endpoint snapshotsftp2.nseindia.com is selectable from the extracted folder using `runtime\python.exe -m apps.outlook --nse-sftp --server 2`.
4. Check the dashboard status for listed files and a fresh **1 MIN SNAPSHOT**. A successful directory listing alone does not verify prices. Check an index and a stock against your licensed display before relying on the feed. Before enabling research estimates, also supply **history.csv** as described above.

Direct mode stores CM01 files in the SFTP subfolder of your NSE folder. It ignores feed.csv. If a licensed downloader already supplies the files, use **folder mode** instead and put the CM01 tree directly inside the NSE folder. You can change the local folder with `runtime\python.exe -m apps.outlook --nse --folder "D:\My NSE data"`.

The expected files for a sample session would include `CM01/DATA/January142026/1.ind.gz`, `CM01/DATA/January142026/1.mkt.gz` and `CM01/SECURITY/January132026/Securities.dat`. The directory uses English MonthDDYYYY. Check that the latest applicable prior EOD security master is present. The app looks back up to seven calendar days. It reads index identifiers 0 and 4 independently. Missing security mappings prevent stock lookup.

The downloader checks today's directory approximately every 30 seconds during trading and every five minutes outside trading. When behind it prioritizes recent files in groups of 60. Actual availability depends on generation, transfer and refresh times. Interval closes use the minute of the NSE logging timestamp as an approximate end time. This field cannot establish exact execution time. A missing, delayed or misaligned update may cause gaps.

Only today's files are ingested. Each mode has its own minutes.sqlite3 cache. Prior CM01 sessions collected by this app support intraday training for up to 28 calendar days. Original downloaded files stay on disk until you remove them. Retain data only as permitted under your agreement. After closing the app, delete old downloaded folders as appropriate. To rebuild a cache, preserve a backup first. Removing the cache discards prior training minutes unless available separately in history.csv. Never share these folders or your keys.

## When forecasts appear

- A visible page checks forecasts every 15 seconds. The regular window is 09:15–15:30 IST. Activity is inferred from timestamps in the supplied feed. There is no separate exchange-status subscription. The model rejects minute origins at least 75 seconds old. The target must fit before or at the close.
- **5 and 15 minutes** need 15 consecutive current closes and at least 500 usable earlier examples across five or more trading dates. Start with about ten full prior sessions. A new subscription can accumulate sessions in the cache. Use history.csv for a faster start. The connector does not buy or download a historical package.
- **1, 2 and 3 calendar months** use daily history. Supply multiple years when possible, up to the latest 1,250 observations. The model requires 160 matured examples and at least six sufficiently separated comparisons per horizon. Daily prices over seven days old are withheld. An intraday monthly estimate uses the latest completed minute provisionally.
- Read the date, feed status and each row's explanation. No synthetic feed takes over on failure. [Forecast checks](FORECASTS.md) explain the historical comparison. The comparison varied by horizon. No live accuracy is established.

## Troubleshooting and verification

| Message or symptom | What to check |
| --- | --- |
| Waiting for files | Check the exact folder and filenames. Windows may hide an extra .txt extension. A blank template supplies no prices. |
| SSH access paused | Check the server fingerprint, key agent, assigned username, IP registration and subscription. Restart after correcting the issue. Never turn off host verification. |
| SFTP failure | Check outbound TCP port 6010. Network failures retry automatically. Verify the alternate endpoint separately if needed. |
| Prices but no direction | Provide completed minutes, previous sessions and daily closes. Verify a continuous reference window, target time and timestamps. |
| Snapshot skipped | Check for truncated gzip files, old dates, changed formats or duplicate intervals. Re-download a corrupt file from the authorized source. |
| Stock missing | Check the prior security master, EQ series and exact symbol. Index availability is independent of the equity master. |

Check-Windows.cmd verifies package integrity and exercises a generated NSE interval and expiry without contacting the exchange. Automated checks use fictional records and a local OpenSSH SFTP server. Production account access, live timing and native Windows execution require validation on a provisioned PC.

## Save and score estimates

Use **Start-NSE-Journal.cmd** for a folder feed with recording enabled. For the licensed connection run `runtime\python.exe -m apps.outlook --nse-sftp --journal` from the extracted folder. Only record when permitted by your data agreement. The normal launcher leaves recording off. The journal saves timestamps, symbols, prices and forecast details in `forecast-journal.sqlite3` in the NSE data folder. This is a local, unencrypted database. Protect the folder and remove the journal after closing the program if you no longer need it.

Revisit each instrument with the same provider and journal enabled. Scoring occurs during refresh. Minute forecasts require the exact target minute. Calendar forecasts use the first available daily close from the target date through seven days later. Maintain complete history to avoid scoring on the wrong day. A reviewed action across the holding period leaves a monthly forecast unscored. The first recorded forecast and outcome for each reference and model version are preserved. Missing prices leave calls pending. There is no background collection while closed. Mixed estimates are scored by their highest probability class. Multiple calls share price history and can have the same outcome.

## Review price discontinuities

For raw daily closes only, optionally save **actions.csv** alongside history.csv. Use the exact header below. These two examples are fictional.

```csv
symbol,ex_date,new_shares_per_old
SAMPLE,2026-01-05,2
EXAMPLE,2026-01-09,1
```

A ratio of 2 halves earlier prices to account for a two-for-one split. A ratio of 1 marks a verified genuine large price move, without changing any price. Check effective dates and ratios with your data provider. Leave out future or unverified events. Never double-adjust an already adjusted series. The app applies known ratios as of the processing day. It does not retrieve dividends, mergers, original announcement times or earlier versions of the file. Unreviewed jumps above 25% interrupt daily windows.
