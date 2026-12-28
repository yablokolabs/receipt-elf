"""Makes the made-up receipts used in the demo. None of them is a real purchase."""
from PIL import Image, ImageDraw, ImageFont
R = {
 "sample-receipt-cafe.png": ["THE NORTH POLE CAFE", "26/12/2026  10:42", "Cappuccino              360.00", "Plum cake slice         180.00",
                             "Veg sandwich            240.00", "GST 5%                   39.00", "TOTAL INR               819.00", "UPI"],
 "receipt-taxi.png": ["CITY CABS BENGALURU", "Trip 26/12/2026 09:10", "Koramangala -> Airport", "Distance 38.2 km", "Fare             1,240.00",
                      "Toll                120.00", "TOTAL INR        1,360.00", "Paid: Card **** 4242", "Purpose: client meeting"],
 "receipt-books.png": ["PAGES & CO. BOOKSELLERS", "27/12/2026  16:05", "Designing ML Systems   2,150.00", "Rust in Action         1,890.00",
                       "Subtotal               4,040.00", "GST 0%                     0.00", "TOTAL INR              4,040.00", "Card ****1881"],
 "receipt-grocery.png": ["FRESHMART SUPERMARKET", "28/12/2026 19:22", "Milk 2L                 130.00", "Eggs (12)               96.00",
                         "Basmati rice 5kg        645.00", "Apples 1kg              220.00", "Christmas cookies       350.00", "TOTAL INR             1,441.00", "UPI"],
 "receipt-pharmacy.png": ["WELLNESS PHARMACY", "28/12/2026 11:47", "Vitamin D3               410.00", "Hand sanitiser           120.00",
                          "Bandages                  85.00", "TOTAL INR                615.00", "Cash"],
 "receipt-coworking.png": ["HIVE COWORKING", "Invoice 2026-1288  29/12/2026", "Day pass x3            2,700.00", "Meeting room 2h        1,200.00",
                           "CGST 9%                  351.00", "SGST 9%                  351.00", "TOTAL INR              4,602.00", "Billed to: Yabloko Labs"],
 "receipt-train.png": ["SOUTH RAIL EXPRESS", "e-Ticket  PNR 4821 09735", "29/12/2026  Bengaluru -> Mysuru", "Train 16022  Chair car  Seat C2/41",
                       "Base fare               465.00", "Reservation fee          40.00", "GST 5%                   25.25", "TOTAL INR               530.25",
                       "Booked for: client workshop"],
}
f = ImageFont.load_default()
for name, lines in R.items():
    img = Image.new("RGB", (540, 50 + 30 * len(lines)), "#fffdf6"); d = ImageDraw.Draw(img)
    for i, line in enumerate(lines): d.text((22, 22 + 30 * i), line, fill="black", font=f)
    img.save(name)
