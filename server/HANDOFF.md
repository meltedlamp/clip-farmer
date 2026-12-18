# Desktop handoff (when the cloud server is blocked)

## Recommendation: a `clipfarmer://` link (custom URL scheme)

The web app opens `blocked.handoff.deep_link`, e.g.

    clipfarmer://clip?v=1&url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DXXXX&count=3&style=bold&moments=1192-1226,1816-1851

Why this is the safest option:
* The browser always shows its own "Open Clip Farmer?" prompt, so nothing happens without the user's click.
* No port is open on the user's PC, so random websites can't drive the desktop app in the background.
* It works from an https page without mixed-content, CORS or Chrome "Local Network Access" permission problems.
* If the app isn't installed, nothing breaks; the page just stays (show "Don't have it? Get the desktop app").

What the desktop app needs (for MEL-11 / the installer, NOT done here):
1. Register the scheme for the current user only (no admin), in the installer:
   `HKCU\Software\Classes\clipfarmer` → `(Default)="URL:Clip Farmer"`, `URL Protocol=""`,
   `shell\open\command` → `"C:\...\ClipFarmer.exe" --handoff "%1"`.
2. On launch with `--handoff <url>` (or forwarded to the already-running instance):
   * Parse with a real URL parser. Accept only `v=1`, action `clip`.
   * `url` must be https and its host must be one of: `youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`, `twitch.tv`, `www.twitch.tv`. Reject anything else.
   * Clamp `count` to 1-5; `style` must be bold|clean|none; `moments` must match `^\d+-\d+(,\d+-\d+)*$` (max 5).
   * Never pass any field to a shell; call yt-dlp as an argument list.
   * Show a confirm screen ("Make 3 clips from <title>?") before starting. Never auto-upload anything.
3. If `moments` is present, download only those parts (± padding); otherwise run the normal moment finder.

## Alternative (not recommended): local API at http://127.0.0.1:8765

The web page could POST the `handoff` object to a local server in the desktop app. Downsides:
* Any website the user visits could also call it unless the app checks `Origin` strictly and requires a
  pairing token, so it's a real attack surface.
* Chrome now asks for "Local network access" permission for public sites calling localhost, which confuses users.
* It only works while the app is already running.
If ever used: bind to 127.0.0.1 only, allow only `Origin: https://clipfarmer-epx.pages.dev`, require a one-time
pairing code shown in the app, accept only the same validated fields as above, and still show a confirm screen.
