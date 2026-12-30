# Yeelight Control

[Português](README.md) · **English**

Windows desktop app to control a Yeelight Color smart bulb over your local network.
It needs no cloud, account or phone. Set white temperature, brightness and color,
and save your own presets. The interface is in Brazilian Portuguese.

<img src="docs/yeelight-control.png" width="600" alt="Yeelight Control window with the bulb on, at 3500 K and 65% brightness">

> Independent project, not affiliated with Yeelight or Xiaomi. Trademarks belong to
> their owners.

## Install

1. In the official Yeelight app, turn on **LAN Control** for the bulb.
2. Download `YeelightControl.exe` from the [latest release](https://github.com/HonoratoAdilson/yeelight-bulb-control/releases/latest).
3. Open it on a computer in the same network as the bulb. There is no installer.

It targets 64-bit Windows 11. Windows 10 should work but is untested. The app was
developed with a `color` model bulb. Other models that use the same protocol may
work in part.

Windows may show **Windows protected your PC**, because the executable has no
Microsoft-trusted signing certificate. If you downloaded it from the page above,
select **More info**, then **Run anyway**. Smart App Control may block the app
without that option.

### Verify the download

From version 1.1.0, GitHub Actions builds each release with a signed
[provenance attestation](https://docs.github.com/actions/security-for-github-actions/using-artifact-attestations).
It proves that the file was built from the code in this repository.

```powershell
gh attestation verify YeelightControl.exe --repo HonoratoAdilson/yeelight-bulb-control
```

Without the GitHub CLI, compare `Get-FileHash YeelightControl.exe` with
`SHA256SUMS.txt` from the same release.

## Features

- White temperature from 1700 K to 6500 K and brightness from 1% to 100%
- Seven color shortcuts and a color picker
- Five built-in presets, plus your own
- Finds the bulb by itself and reconnects when it comes back
- Works with the keyboard

## Privacy and security

The app only talks to your local network. It has no telemetry, account or automatic
update. Settings and the error log stay in `%APPDATA%\YeelightControl`.

The Yeelight protocol has no password or encryption. While **LAN Control** is on,
any device in your network can control the bulb, with or without this app. To report
a vulnerability, see [SECURITY.md](SECURITY.md).

## Develop

Use Python 3.12 with Tk.

```powershell
python -m pip install -r requirements.txt
python app.py
python -m unittest discover -s tests -v
```

The tests use simulated bulbs. The [protocol notes](docs/protocolo.md), in Portuguese,
cover the JSON-RPC messages and the `yeelight.py` command line.

## License

[MIT](LICENSE). Each release lists the licenses of the bundled libraries in
`THIRD_PARTY_LICENSES.txt`. The bulb icon was made with an AI image generator.
