# join-kasa

Connect a legacy Kasa smart plug to Wi-Fi when the mobile setup flow gets stuck.

A small Python CLI that runs offline with **no third-party dependencies**. Read the plug's information, ask it to scan for networks, send Wi-Fi credentials through a hidden terminal prompt, then discover it on your home network.

## Why this exists

In one verified HS103 setup, the Kasa iPhone app displayed no Wi-Fi networks and manual setup repeatedly failed. The phone could still connect to the plug's temporary network. Direct local diagnostics found that the plug could see the home network, and a direct join request succeeded. The device was subsequently discovered on the home LAN and the owner confirmed success.

This is a workaround for that observed setup failure, not a diagnosis of every Kasa connection problem. It does not establish whether the cause was the app, iOS, or another part of provisioning.

## Compatibility

Verified with **HS103(US)**, label hardware **US/5.6**, reported hardware **5.0**, firmware **1.0.13 Build 240117 Rel.162355**, on an eero mesh network using WPA2.

The tool uses the legacy Kasa XOR protocol on TCP/UDP port 9999. Other models and operating systems have not been verified. Newer SMART/KLAP/AES devices are outside its scope. A timeout does not by itself prove a defective device. It does not update firmware, reset devices, change router settings, or register a plug to a TP-Link account.

## Quick start (macOS)

Download or clone this project **before switching Wi-Fi**, and make sure Python 3.9 or newer works:

```sh
git clone https://github.com/rjchicago/join-kasa.git
cd join-kasa
python3 join_kasa.py --help
```

If Python prompts to install developer tools, complete that while you still have internet. No package installation is needed for this project.

1. Plug in the Kasa device. Put it in setup mode using its model's instructions. On the verified HS103, slow alternating blue/orange indicated setup mode. Avoid resetting a working plug unnecessarily.
2. Connect your computer's Wi-Fi to the plug's `TP-LINK_Smart Plug_XXXX` network. A no-internet warning is expected. On a Wi-Fi-only computer, online chats and websites may disconnect; these commands work offline.
3. Run:

```sh
python3 join_kasa.py info
python3 join_kasa.py scan
```

The default plug address is `192.168.0.1`. For a different address, use `--host ADDRESS` **before** the command. If info fails, stop and check the computer's IP, route, VPN, and model compatibility. If scanning succeeds with `[]`, the plug reported zero networks; this is different from a failed scan.

4. If your home SSID appears with `key_type: 3` (the verified WPA2 configuration), join it:

```sh
python3 join_kasa.py join 'YOUR_HOME_SSID'
```

Enter the **home Wi-Fi password**, not your TP-Link account password, at the hidden prompt. No password command-line argument is supported. The tool does not save passwords or write logs. It sends credentials to the specified plug over the legacy local protocol, whose XOR encoding is not secure encryption. Only use it on your intended device's setup network. Passwords necessarily exist briefly in process memory.

This version sends key type 3; other network security configurations have not been tested. Do not weaken your network to open Wi-Fi or WEP to use it.

5. Wait about 60 seconds and reconnect your computer to your home Wi-Fi. Verify:

```sh
python3 join_kasa.py --timeout 6 discover --mac AA:BB:CC:DD:EE:FF
```

Replace the example MAC with your plug's label MAC. Without `--mac`, discovery lists all responding legacy devices. A matching response at a home-network IP confirms local connectivity. You can then query that address:

```sh
python3 join_kasa.py --host 192.168.1.123 info
```

Finally, open Kasa on a phone connected to your home Wi-Fi. Cloud/account registration is separate and may still require the official app. Do not reset a successfully connected plug just because it has not appeared in the app yet.

## Interpreting results

| Result | Meaning / next step |
| --- | --- |
| `info` succeeds | The local legacy API is reachable. |
| Scan shows the home SSID | Network visibility works; association still needs testing. |
| Scan succeeds with an empty list | The device returned no networks. Compare another plug or a nearby known 2.4 GHz network. |
| Request fails | This is not an empty scan. Check connectivity and protocol support. |
| Join accepted | The plug accepted credentials; verify connection after switching Wi-Fi. |
| Join loses its reply | The plug may have switched networks. Verify before sending credentials again. |
| Discovery finds nothing | Broadcasts may be blocked. Check router clients for the label MAC, then query its IP directly. |

Discovery uses `255.255.255.255` by default. For networks that require a subnet-directed broadcast, use `discover --broadcast YOUR_SUBNET_BROADCAST`. Do not assume every network uses a `/24` subnet.

Exit codes: `0` successful query or accepted join, `1` failure or no discovery matches, `2` uncertain join outcome (also argparse usage errors), `130` interrupted.

## Reporting compatibility

Issues and pull requests are welcome. Include model, label/reported hardware versions, firmware, OS, which step failed, and the error type. Redact SSIDs, IPs, MACs, serial numbers, account details, and passwords before posting. Scan output includes nearby network names; do not publish it unedited.

## Development

```sh
python3 -m unittest discover -s tests -v
```

Tests use mocked sockets; they do not provision hardware. The original diagnostic/join sequence was tested on the device described above; this generalized CLI still needs wider hardware validation.

## References and attribution

The legacy protocol was documented by [SoftScheck](https://github.com/softScheck/tplink-smartplug). The maintained [python-kasa project](https://github.com/python-kasa/python-kasa) documents and implements broader device support; its [`IotDevice` implementation](https://github.com/python-kasa/python-kasa/blob/master/kasa/iot/iotdevice.py) was consulted for scan/join method names and the onboarding fallback. This project implements a small independent client and is not affiliated with TP-Link or python-kasa.

For official setup/reset guidance, use [TP-Link support](https://www.tp-link.com/us/support/faq/2229/).

MIT licensed. Kasa and TP-Link names belong to their respective owners.
