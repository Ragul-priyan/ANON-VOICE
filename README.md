# Anon Voice

**Speak. Bill. Done.**

A voice-first billing app for small shops. The owner speaks the sale, the app reads it back for confirmation, makes the bill and updates the stock. It runs in a browser on a phone or a laptop, in Tamil or English, and it also works by tapping for anyone who would rather read the screen.

## What it is for

Most billing apps assume the owner can read a screen full of fields. Writing a bill that way means spelling item names, remembering prices and doing the maths while a customer waits at the counter.

Anon Voice replaces that with one sentence: "Colgate 2, rice 3 kg, egg 6". The app matches the items against the shop's own stock list, prices them, reads the total back, and makes the bill.

It is built for village and small shop owners who can speak but cannot read or write, and for blind shopkeepers. Because the person using it may not be able to check a screen, the app always says what it heard and asks before it saves anything.

**Live demo:** https://anon-voice-j3tg.onrender.com

The demo runs on the free tier of Render, so the first load can take 30 to 60 seconds while it wakes up. You will see "Connecting..." until it is ready. The shop in the demo is sample data, not a real shop.

**Status:** a personal project, built and tested by one person. It has not been tested in a real shop yet.

## How to use it, start to end

1. **Open the app.** The opening screen shows the awning logo, "Anon Voice", "Speak. Bill. Done." and "Connecting...". When it is ready it says "Hi, I am Anon" out loud.

2. **Create your shop account.** Enter your name, your mobile number, your shop name and a password of at least 4 characters. The shop name is what shows in the header and on every bill. After that the app opens straight into your shop on that device, and it keeps you signed in until you log out.

3. **Pick the language.** The switch in the header moves between English and Tamil. Switching speaks a hello in the language you just chose. Every label, spoken line and message follows that language, and the mic understands both languages either way.

4. **Put your stock in.** Open the Stock tab and press "+ Add new item": item name, selling price, cost price (leave it empty if you do not know it), opening quantity and a low-stock alert limit. You can also add an item by voice: press Speak and say the name and quantity, and it asks for the buying price, selling price, quantity and alert limit one at a time. If you speak an item that is already in stock, the quantity is simply added and it does not ask the rate again; a brand-new item still asks for its rate. Units are piece, packet, kg, litre and box. To try the app without typing a stock list, Profile has a Sample stock button that loads a starter list of common shop items.

5. **Make a bill.** Open the Bill tab, press Speak once and say everything in one sentence: "Colgate 2, rice 3 kg, egg 6". The app shows each item with its quantity and amount, reads the list and the total back to you, and asks you to confirm. The mic then opens by itself, so all you have to do is say yes or no. Nothing is saved until you say yes. If something is wrong, say the correction ("no, 30") or tap the plus and minus buttons, and the app reads the new list and total back and asks again. If you name something that is not in stock, it asks whether to add it to stock and to the bill. When the list is right, say yes.

6. **Give the bill to the customer.** Type or confirm the customer's name and their 10 digit mobile number. The app draws the bill as a picture. "Send to this number" opens WhatsApp with the picture attached and ready to send. "Send as text" opens WhatsApp with the bill as text instead. "No bill" saves the sale without sending anything. The app cannot see whether WhatsApp actually sent the message, so the last press is yours.

7. **See how the day is going.** Home shows Today Profit and Today Sales, each with a comparison to yesterday, and Today, Week and Month tabs. On Week and Month there is a date button to jump to a day. The total sales card opens a breakdown of what was sold in that period, and the Today bills card opens the bills day by day.

8. **Keep your customers.** The Customers tab lists every saved customer with a mobile number and a bill history by day. Search by name or number. You can add a customer by voice (say the name, then the number) or by typing, and edit or delete one with the pencil and bin icons.

9. **Delete a customer by voice.** Say the customer's name after the delete word. The app asks you to say yes or no before it removes them, and their past bills stay in the history without the name.

10. **Record damage.** On the Stock tab, say what was damaged and how much ("rice 2 kg damaged"). It takes the item and the quantity and records the loss at the cost price, without asking you for any prices. The app reads it back and asks you to confirm. Today's damaged count and today's loss show on the Stock tab, and Damage history lists the past days with the item, quantity, loss and time.

11. **Watch the low stock.** The filter at the top of the Stock tab switches between All, Low stock and Damage. Rows are coloured: red for almost out, yellow for low, green for enough. "Things to buy (low stock)" builds a shopping list you can send to your own WhatsApp once your number is saved.

12. **Check the shop in Profile.** Shop name, your name and phone, Change store name (the name, address and phone that print on the bill), your WhatsApp number, Backup, theme, Today's summary, Sales history, sample stock, your Google account and Logout.

13. **Turn the sound off when you need to.** The speaker button in the header turns the spoken replies on and off, for a shop where the owner would rather the phone stayed quiet.

## How the voice behaves

- One tap starts it. From there the app keeps the conversation going by itself: when it has read a bill back and asked you to confirm, the mic opens on its own so the owner only has to say yes or no. There is no button to press at that step.
- After any change, whether you said it or tapped plus or minus, the app reads the current items and total again and asks for confirmation.
- Each mic does one job. The bill mic takes items. The stock mic takes an item and a quantity. The confirm step takes only yes or no. Anything else it hears is ignored, silently, with no "I did not understand" reply.
- It waits for real speech. Room noise, songs and talk in the background do not count as an item and do not stop the recording.
- Speaking an item that is already in stock adds the quantity without asking the rate. A new item asks for its rate.
- Damage takes the item and the quantity only, and counts the loss at the cost price.
- Ask for the date or the time and it says the full date in words and the time, on any page.
- The app calls this Damage everywhere; in Tamil mode the same word is shown in Tamil.

## Layouts

The same app, the same five tabs and the same bottom navigation bar on both. Nothing is hidden on either one.

**On a phone**

- One narrow column that fills the screen, from the shop name and date at the top to the bottom navigation bar.
- The five tabs sit in a bar along the bottom: Home, Bill, Customers, Stock and Profile.
- The floating Speak button sits above the navigation bar, and every page keeps enough space at the bottom that the last line of content scrolls clear of it.
- The page scrolls, while the bottom navigation bar and the Speak button stay in place.

**On a laptop**

- The same bottom navigation bar, and the same single column of content, now laid out for a wide screen. The column stays a readable width instead of stretching across the whole window, and the header and cards use the width that is available.
- The profit cards on Home spread into a wider grid, and the rows in the stock, customer and bill lists are wider, so long item and customer names fit on one line.
- The floating Speak button sits at the bottom right of the content column, and every page keeps bottom padding so no line ever ends up underneath it.
- There is no sidebar and no second column: it is the same app at a bigger size, so a shop owner who learns it on the laptop already knows it on the phone.

## Features

### Home

- Today Profit and Today Sales, each compared with yesterday
- Today, Week and Month views, with a date picker on Week and Month
- Total sales for the period, and a breakdown of the items sold
- Buying price, gross profit and net profit for the period, each with a one-line explanation of what it means
- Today bills, which opens the bills day by day
- Ask the mic a question like "how much did I sell today" and it answers out loud

### Bill

- Voice billing, several items in one sentence
- The mic opens by itself at the confirm step, so the owner only says yes or no
- After every change, spoken or tapped, the items and total are read back and confirmed again
- Plus and minus buttons to change a quantity, and spoken corrections, without starting the bill again
- Type-ahead search for when you would rather tap than speak
- An item that is not in stock is offered as a new stock item instead of stopping the bill
- Customer name and 10 digit number, with saved customers shown as chips you can tap
- The bill as a picture to WhatsApp, the bill as text, or no bill at all
- Every saved bill updates the stock and the day's totals

### Customers

- A saved list with search by name or number
- Add by voice (name, then number) or by typing
- Every customer is saved with a mobile number
- Edit and delete with the pencil and bin icons
- A bill history for each customer, day by day
- Delete by voice, with a yes or no before anything is removed

### Stock

- The item list with quantity, selling price and a colour for the stock level
- Add, restock, rename and delete by voice or by tapping
- An item already in stock has its quantity added without asking the rate again
- Damage by voice: the item and the quantity, counted at the cost price
- Filter: All, Low stock or Damage, with a damage history by day
- A low stock list you can send to your own WhatsApp
- Units: piece, packet, kg, litre and box

### Profile

- Shop name and owner details, with Change store name for the name, address and phone that appear on the bill
- Your WhatsApp number, used for the daily summary and the low stock list
- Backup, which downloads all of the shop's data as one file
- Theme: light or dark
- Today's summary, sent to WhatsApp
- Sales history: every bill
- Sample stock: add or clear a starter list of items
- Google account: link or remove, used to recover a forgotten password
- Logout

The language switch and the sound button sit in the header on every page.

## How it is built

- **Front end:** one `index.html` page, plain HTML, CSS and JavaScript, no framework. A single column with a bottom tab bar on both phone and laptop, a floating Speak button, and a layout that widens on a large screen.
- **Back end:** `main.py`, a FastAPI app served by uvicorn. It handles bill parsing, stock, customers, history, damage, backup and accounts, and returns JSON to the page.
- **Speech:** Sarvam AI. Speech to text is `saaras:v4`, which handles Tamil, English and mixed speech. Text to speech is `bulbul:v3`.
- **Understanding a sentence:** the built-in rules do this. They match the spoken words against the shop's own item names and aliases, read the quantities and units, and return the lines they understood. This is what runs by default and nothing else is needed for the voice to work.
- **Gemini, if you turn it on:** with `GEMINI_API_KEY` set, the app also asks Gemini in two small places. On the Bill page it cleans up a misheard sentence and keeps only the sale part, so "shop 2" becomes "soap 2". When a spoken word is not in the built-in product list, it asks Gemini whether that word is something a shop sells. Without the key, or if the call fails, the rules handle both cases.
- **Data:** Postgres when `DATABASE_URL` is set (the live demo uses a Neon database), otherwise JSON files in `DATA_DIR`.
- **Accounts:** mobile number and password. A device stays signed in until you log out. Google sign-in uses Google Identity Services with `GOOGLE_CLIENT_ID`.
- **Hosting:** Render, redeploying on every push to the GitHub repository.

## Run it locally

1. Clone or download this repository and open the folder.
2. Create a virtual environment and install the packages.

```
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS or Linux
pip install -r requirements.txt
```

3. Create a `.env` file in the project folder with your Sarvam key.

```
SARVAM_API_KEY=your_sarvam_key
```

The app works without any of the following. Add one only if you want what it does.

```
GEMINI_API_KEY=
GOOGLE_CLIENT_ID=
DATABASE_URL=
DATA_DIR=data
```

| Variable | What it does |
| --- | --- |
| `SARVAM_API_KEY` | Speech to text and text to speech. Without it the voice does not work. |
| `GEMINI_API_KEY` | Optional, and the app runs fully without it. Adds a Gemini cleanup of a misheard bill sentence and a check on a word the built-in product list does not know. |
| `GOOGLE_CLIENT_ID` | Optional. Turns on Google sign-in and password recovery. |
| `DATABASE_URL` | Optional. Store data in Postgres instead of JSON files. |
| `DATA_DIR` | Optional. Folder for the JSON files when there is no database. |

4. Start the server.

```
python -m uvicorn main:app --reload
```

On Windows, if `python` opens the Microsoft Store, use `py -m uvicorn main:app --reload` instead.

5. Open http://localhost:8000. The browser asks for the microphone the first time, so allow it. The mic needs https or localhost to work.

## Screenshots

Every screenshot is from the running app with sample data. The demo shop is "Lakshmi Stores" and the profile name is "anon". No real shop, customer or phone number is shown. These are taken in the laptop layout, 1366 wide. Home is shown in both Tamil and English; the other pages are in English.

| Opening | Home, Tamil |
| --- | --- |
| <img src="screenshots/anon_voice_1_opening.png.jpeg" width="240" alt="Opening screen with the awning logo, Anon Voice, Speak. Bill. Done."> | <img src="screenshots/anon_voice_2_home_tamil.png.jpeg" width="240" alt="Home page in Tamil with today's profit and sales"> |

| Home, English | Bill |
| --- | --- |
| <img src="screenshots/anon_voice_3_home_english.png.jpeg" width="240" alt="Home page in English with today's profit and sales"> | <img src="screenshots/anon_voice_4_bill.png.jpeg" width="240" alt="Bill page with three items and the total"> |

| Customers | Stock |
| --- | --- |
| <img src="screenshots/anon_voice_5_customers.png.jpeg" width="240" alt="Customers page with the saved customers"> | <img src="screenshots/anon_voice_6_stock.png.jpeg" width="240" alt="Stock page with the product list"> |

| Low stock | Profile |
| --- | --- |
| <img src="screenshots/anon_voice_8_low_stock.png.jpeg" width="240" alt="Stock filtered to low stock, with the filter menu open"> | <img src="screenshots/anon_voice_7_profile.png.jpeg" width="240" alt="Profile page with the shop name, backup and theme"> |

| Bill share | |
| --- | --- |
| <img src="screenshots/anon_voice_9_bill_share.png.jpeg" width="240" alt="Bill ready card with the bill preview and the share buttons"> | |

## A note on the numbers

The figures in the screenshots (sales, bills, damage) come from the sample shop, not from a real shop's books. Nothing in the demo is real customer data.
