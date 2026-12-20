# Lab Setup - Cisco DevNet Catalyst 8000V Sandbox

NetRewind is demonstrated on Cisco's free **DevNet Sandbox**.  Nothing has to be installed
and no router licence is needed; you only need a free Cisco.com account and internet access.

| Sandbox | Access | Private? | Use it as |
|---------|--------|----------|-----------|
| **Catalyst 8000V Always-On** | Click *Launch*, get your own username/password. Host `devnetsandboxiosxec8k.cisco.com`, NETCONF port 830, **no VPN** | No - shared with other users | **Primary** (development checks and the video) |
| **IOS XE on Catalyst 8000v** (reservable) | Reserve a time slot; connect with Cisco Secure Client (AnyConnect) VPN; device usually `10.10.20.48` | Yes, for your booking | **Backup** if the Always-On lab is down or crowded |
| **Catalyst 9300** (physical switch) | Launch from the catalog; NETCONF is enabled | Per launch | Second backup |

> Sandbox details change - always copy the host, port, username and password from the
> sandbox's **Access Details** panel rather than from this page.

## 1. Launch the sandbox (Miko, the sandbox owner)

1. Go to <https://devnetsandbox.cisco.com> and sign in with your **Cisco.com** account.
2. Search for **Catalyst 8000** and open **Catalyst 8000V Always-On**.
3. Click **Launch**, choose a duration, launch again, and wait until it is **Active** (1-2 min).
4. Open **Access Details**: copy the **host**, **username** and **password**.
5. Put them in your `.env`:
   ```ini
   NETCONF_HOST=devnetsandboxiosxec8k.cisco.com
   NETCONF_PORT=830
   NETCONF_USERNAME=<username from Access Details>
   NETCONF_PASSWORD=<password from Access Details>
   ```
   **The credentials change with every launch** - update `.env` each time you relaunch.

## 2. Test the connection

```bash
ssh <username>@devnetsandboxiosxec8k.cisco.com                 # CLI → Cat8000V#
ssh <username>@devnetsandboxiosxec8k.cisco.com -p 830 -s netconf
# a <hello> with capabilities scrolls past → Ctrl+C
```

Then, from the repository folder (once the CLI is merged in Sprint 3):

```bash
netrewind check        # session open, "changes will be written to the running datastore"
netrewind backup --label first-test
```

## 3. Sandbox etiquette - it is a shared router

Other people use the same Always-On router at the same time and every user is an
administrator.  To keep your demo working and avoid breaking theirs:

* **Never touch** `GigabitEthernet1` (the management interface), AAA settings, user accounts
  or `netconf-yang`.  Changing them can lock everyone out, including you.
* **Use team-unique objects.**  Our demo files use `Loopback8101-8103` and `10.81.x.x`,
  and put "NetRewind" in every description.  Before demo day, check nobody else uses them:
  ```text
  Cat8000V# show ip interface brief | include Loopback81
  Cat8000V# show ip route 10.81.0.0 255.255.0.0 longer-prefixes
  ```
  If they are taken, pick other numbers and update the three files in `changes/`.
* **Do not enable the candidate datastore.**  (If someone else does, NetRewind notices and
  switches to *edit candidate + commit* automatically.)
* **Clean up after rehearsals** (step 5).
* The MOTD banner is a single setting shared by everyone.  NetRewind always restores the
  banner it found, but note the original text before rehearsing (step 4).
* The sandbox may be reset or restarted by Cisco at any time; nothing on it is permanent.

## 4. Watch the changes on the router (for the video)

Keep an SSH session to the sandbox open next to NetRewind:

```text
Cat8000V# show running-config | section Loopback81|banner motd
Cat8000V# show running-config | include ip route 10.81
Cat8000V# show ip route static
```

Run them **before**, **after a successful change** and **after a rollback**.  For our
objects, the third output must match the first.

## 5. Clean up between rehearsals

```text
Cat8000V# configure terminal
Cat8000V(config)# no interface Loopback8101
Cat8000V(config)# no ip route 10.81.100.0 255.255.255.0 Null0
Cat8000V(config)# banner motd ^<the original banner text you noted>^
Cat8000V(config)# end
```

(The two failure demos clean up after themselves - that is the point of NetRewind.)

## 6. Demo-day plan

* **30 minutes before recording:** launch (or relaunch) the sandbox, update `.env`, run
  `netrewind check`, check that Loopback81xx and 10.81.x.x are free, and note the banner.
* **If the Always-On lab will not launch or is unusable:** reserve the *IOS XE on Catalyst
  8000v* sandbox (connect the VPN, then change `NETCONF_HOST`/credentials in `.env`).
  The demo files work unchanged on any IOS XE router.
* Book the backup reservation in advance for your recording slot if you can.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Launch fails / "Stopped working" | Retry in a few minutes; otherwise use the backup sandbox. |
| `Authentication failed` | The launch expired or you relaunched - copy the new credentials into `.env`. |
| `Cannot reach ...:830` | Check your internet/firewall allows outbound port 830; for the reservable sandbox, is the VPN connected? |
| `Could not lock ... after 3 attempts` | Another user is changing the router - wait a minute and run again. |
| Slow or timing out | The shared router is busy - `NETCONF_TIMEOUT=60` (default in `.env.example`) or higher. |
| Health check `UNKNOWN` | The router returned no operational data for that model; the change is kept and a warning is logged. |
| `demo_fail_device_reject` is **accepted** | Replace change 3 with a second loopback that reuses change 1's address (`number: 8104`, `ip: 10.81.2.1`) - IOS XE always refuses overlapping addresses. |
