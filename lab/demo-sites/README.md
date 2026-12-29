# Three demo websites

A shop, a hospital and a money wallet, small but real: every part is its own program. They run on your computer and send their health data to AEGIS, as the app of a company would. You break them with a button, and AEGIS has to find out why.

| Website | Parts | You can break |
|---|---|---|
| **Pen & Paper**, a shop | website, orders, stock, payment | a mistake in the payment code, a stopped payment server, slow payments |
| **City Care**, a hospital | website, booking, doctors, reminders | a stopped booking server, reminders that fail without anybody noticing, a slow list of doctors |
| **Pocket Pay**, a wallet | website, login, accounts, database | a stopped database, a wrong sign-in key, the whole platform |

## Start it

You need [Node.js](https://nodejs.org) 22.15 or newer. It works on Windows, Mac and Linux.

1. Get the code: on GitHub, **Code**, then **Download ZIP**, and unpack it. Or `git clone`, or `git pull`.
2. Open a terminal in the folder `lab/demo-sites`.
3. The first time only: `npm install`
4. `npm start`
5. Open http://localhost:4000

## Connect a website to AEGIS

1. On the control page, press **Start** at a website.
2. In AEGIS, open **Set-up**, step 2. Choose **A test app**, give the short name `shop`, `clinic` or `bank`, and press **Connect my app**.
3. Copy the box with the command. Paste it on the control page under **Connect to AEGIS**. Do not use a terminal for it: these websites already have the helper that the command installs.
4. After about a minute, AEGIS shows that data arrives.

Use one connection for each website, and keep all three in one company. The key is saved in `.keys.json` on your computer only, and git ignores that file.

## Show it

1. **Connect 35 minutes before the show** and leave it running. AEGIS needs half an hour to learn what is normal.
2. Open the website and buy something. It works.
3. Press a fault. Try to buy again: the website fails for everybody.
4. AEGIS notices it by itself, opens an incident and sends the message to Slack and email. The control page shows how long ago you broke it.
5. Open the incident in AEGIS and see which part it names. Then press **Show the right answer** and compare.
6. Press **Repair**. After about 7 minutes, AEGIS says that it works again.

## What AEGIS found in our test

Tested on 29 December 2026 on one computer, with a local AEGIS, about half an hour of normal visits and then one fault. Each fault was tried once.

| Fault | Message after | Right part in the message | Right part on the Investigation page |
|---|---|---|---|
| **Database stops** (wallet) | 48 seconds | yes | yes, "confidence: low" |
| **Mistake in the payment code** (shop) | 68 seconds | yes | yes |
| **Reminders fail** (hospital) | 68 seconds | yes, with the missing file | yes |
| **Payment becomes slow** (shop) | 64 seconds | yes | yes |
| **List of doctors becomes slow** (hospital) | 64 seconds | yes | yes |
| Payment server stops (shop) | 68 seconds | yes | no, it names orders, which calls payment |
| Booking server stops (hospital) | 68 seconds | yes | no, it names website, which calls booking |
| Sign-in key changed (wallet) | 88 seconds | yes | no, "No fault found" |
| Whole platform stops (wallet) | 3 minutes 45 seconds | yes, "the platform has stopped" | no, too little data |

**For the judges, use the first five**: there the message and the Investigation page agree. The others are good to show the fast message.

No false alarm came in the half hour before the faults. After the repair, "Working again" came after 6 to 7 minutes (whole platform: 2 minutes). AEGIS also noticed three loud faults after only about 3 minutes of normal visits, but slow parts, sign-in problems and a stopped platform need the half hour.

## Good to know

- The visitors are automatic, and the faults are real only for these small programs. Say so to the judges.
- The websites are only on your computer, so step 1 of the Set-up page (a public address) cannot check them.
- **Storage:** AEGIS keeps 100 MB for each company, for 7 days. One website needs about 15 MB in an hour, all three about 45 MB. When it is full, nothing new arrives. So press **Stop** when you do not need a website. A connected website also stops by itself after 90 minutes. Then it needs the half hour again.
- After a repair, wait about 10 minutes before the next fault on the same website. Or use another website.
- Tests: `npm test`.
