# Phosphor Share

<!-- Read by people, and by Phosphor Local AI's manual (CH7). Same layout as its own:
     ## a section, ### a question, then the answer. Keep every answer able to stand alone. -->

## Phosphor Share: sending files between devices

### What is Phosphor Share?
Phosphor Share sends files, folders and short messages between your own devices on the same
network. No account, no cloud, no server in between. The other device needs either Phosphor
Share or the LocalSend app (Android, iPhone, Windows, Mac, Linux).

### How do I send a file with Phosphor Share?
Open Phosphor Share. Drop files on the window, or press **Files** or **Folder**. Press **Send**
next to the device. Someone has to say yes on the other device, unless it trusts this PC.
In a terminal: `phosphor-share send "DEVICE NAME" FILE`.

### How do I get files from my phone with Phosphor Share?
Install LocalSend on the phone and open it. Open Phosphor Share on the PC and leave it on. On
the phone, choose the files in LocalSend and tap this PC's nickname. Press **Take it** on the
PC. The files are in the Share folder inside Downloads.

### Why can't Phosphor Share see my device?
- Share or LocalSend must be open on the other device.
- Both must be on the same network. Guest Wi-Fi often keeps devices apart.
- A VPN on either one can hide it.
- This PC's firewall may be in the way. Share says so and offers **Open it**. In a terminal:
  `phosphor-share firewall`.
- If it still isn't there, choose "Can't see your device?" and type its address.

### What name do other devices see in Phosphor Share?
A made-up nickname, like "Quiet Lantern". Never the computer's real name, unless you switch
that on. Change it with the **Change** button, or `phosphor-share name set NAME`.

### Should Phosphor Share show this PC's real name?
Better not. Everyone on the same network would see it, also in a café or a hotel. Computer names
often give away a person's name, a company or the model. Share explains this and asks before it
does it.

### What does trusting a device in Phosphor Share do?
Share remembers the device's key. Its files then arrive without asking, and no other device can
take its place, even with the same name. Between two PCs with Share, compare the six words first:
both must show the same ones. Take trust back with **Forget this device**.

### What does the red warning in Phosphor Share mean?
A device uses the name of one you trust, but doesn't have its key. If LocalSend was installed
anew on your phone, that's the reason: forget the old one and trust the new one. Otherwise refuse.

### Where do received files go in Phosphor Share?
Into the Share folder inside Downloads. Change it in Settings. Share never overwrites a file and
never opens one.

### Can a local AI send files with Phosphor Share?
Only after you allow it, in Share under Settings, Phosphor Link. It can then ask to send files
from your ordinary folders to a device you trust. Share shows the device and every file, and
nothing goes until a person presses Send. Models make mistakes, so check both each time. A model
can't see what you receive, can't trust a device, and can't switch this on.
