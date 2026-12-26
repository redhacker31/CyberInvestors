# Live NSE prices with FYERS Standard

Use the **Connections** page in **Start-CyberInvestors.cmd**. The separate Start-Live-Forecasts.cmd reads a folder.

FYERS lists its Standard API plan as free for FYERS clients. You need your own active FYERS trading and demat account with NSE data access and an internet connection. A non-trading app can access market data without a static IP. No Upstox login, paid data subscription or separate CSV history is needed for this route. Review the [FYERS API terms](https://fyers.in/terms-and-conditions-api) and your account terms for any unrelated fees or restrictions. Use the feed only as permitted. Never share it.

## One-time setup

1. Extract the full folder and run **Check-Windows.cmd**. Run **Check-FYERS.cmd** to test the public directory and the HTTPS endpoint. These checks use no login.
2. Open the [FYERS API Dashboard](https://fyers.in/web/api-dashboard/user-apps). Create a **non-trading** app for your own use. Choose the market data permission if prompted. Use the exact FYERS redirect URL below.
3. Keep your app ID and secret private. Do not send them in chat, email or screenshots.

```text
https://trade.fyers.in/api-login/redirect-uri/index.html
```

## Sign in each trading day

1. Start **Start-CyberInvestors.cmd** and leave its console open. Go to **Connections → FYERS Standard**. For private local performance tracking, enable recording before login only if your data terms permit storage.
2. Enter the full app ID, including its suffix. Choose **Get login link**, then **Open FYERS sign-in**. Enter your user credentials and two-factor authentication only on FYERS.
3. After the redirect, copy the full return address from the browser address bar. Paste it into the hidden return URL field in CyberInvestors. Enter the app secret in the other hidden field. Choose **Connect FYERS**. Clear the clipboard and close the redirect tab. A mismatched or expired return link requires a fresh sign-in.
4. If you already have a valid daily access token, use the alternate token section with your app ID. The app does not need your password or TOTP seed. The provider session and access token are kept in memory. The Web SDK uses the session inside an isolated frame. Do not share the private local launcher URL. Browser history, clipboard tools and extensions can expose sensitive information.
5. Use Ctrl+K and type an NSE symbol, such as SBIN. Nifty 50 and Bank Nifty are pinned. Star up to ten equities. The first forecast can take longer as the software loads and prepares historical data.
6. To end local access, choose **Disconnect and return to demo**, then stop the launcher with Ctrl+C. Use FYERS to revoke provider access if needed. FYERS says tokens expire daily at 06:30 IST.

## Confirm the connection

| Display | What it verifies |
| --- | --- |
| Demo feed | Fictional data. A failed sign-in leaves the previous source selected. |
| FYERS Standard | A login-time API request returned at least one valid index quote. |
| Snapshot | A one-time price lookup. The time is when the app received it. Use **Refresh watchlist snapshots** to request another batch. |
| Live | A fresh, timestamped message in the current regular session. This is a display of the latest update, not a recording of every trade. |
| Received | The provider sent an index update without an exchange timestamp. Only the local receipt time is known. |
| Close or Daily close | A completed observation. The latest quote has expired, the market is closed or live updates are unavailable. |
| Waiting or No estimate | The session, permissions, freshness or history do not support that result. Check **Connections** and try **Restart stream** if the socket was interrupted. |

During regular hours confirm that **Live** appears with a changing time on an active equity. Switch to both indices to verify their individual updates. An account login alone cannot confirm fresh ticks. Quotes expire after ten seconds. An unverified receipt never becomes a verified exchange price. No stream message is used as a forecast candle.

The terminal requests minute and daily candles from the FYERS History API. It filters incomplete bars and uses up to 28 calendar days of intraday history and about five years of daily history, depending on availability. The intraday model requires recent completed one-minute bars. The 5-minute and 15-minute estimates pause when the data is too old, at session boundaries and when history is insufficient. The 1, 2 and 3 calendar month models use the available closes. Market holidays and special sessions can leave intraday estimates unavailable. Forecasts are experimental. Paper accounts continue to use synthetic data.

## Troubleshooting

- Verify your PC date, time and time zone. Check your internet connection and allow HTTPS and secure WebSockets to FYERS. Keep certificate verification on.
- If sign-in fails, use the exact registered redirect and a fresh link. If returning from the login page lost the query parameters, use the daily access token option.
- If the directory download fails, search by exact symbol. If a data limit is reached, stop requests and wait for the provider window to reset. Other apps using the same account share plan limits.
- The desktop interface updates about once per second. Quotes and completed candles update independently. The backend loads the selected instrument's history, with a local request budget and no automatic upgrade to a paid plan.

## Provider references

[Standard pricing](https://support.fyers.in/portal/en/kb/articles/does-fyers-charge-any-subscription-fees-for-trading-api) · [Setup](https://support.fyers.in/portal/en/kb/articles/how-to-get-started-with-fyers-api-a-step-by-step-guide) · [Authentication](https://fyers.in/api-docs/v3/api/authentication/individual-app/) · [Historical prices](https://fyers.in/api-docs/v3/api/market-data/historical-data/) · [Data socket](https://fyers.in/api-docs/v3/api/websockets/data-socket/data-socket-symbol-update/) · [Plan limits](https://support.fyers.in/portal/en/kb/articles/what-are-the-fyers-api-rate-limits-for-standard-and-prime-plans)

For source builds, place the [official Web SDK 1.3.0](https://cdn.fyers.in/js/sdk/1.3.0/fyers-web-sdk-v3/index.min.js) next to the CPython distribution as fyers-web-1.3.0.js. The Windows packager checks its pinned SHA-256 digest and installs it under runtime. The desktop checks the same digest before serving it. See the [SDK documentation](https://fyers.in/api-docs/v3/getting-started/sdks-and-libraries/) and the [package license](https://www.npmjs.com/package/fyers-web-sdk-v3/v/1.3.0).
