"""Makes the made-up receipts used in the demo, in US dollars. None of them is a real purchase or a real shop."""
from PIL import Image, ImageDraw, ImageFont
R = {
 "sample-receipt-cafe.png": ["THE NORTH POLE CAFE", "12/26/2026  10:42 AM", "Cappuccino                $5.50", "Plum cake slice           $3.75",
                             "Veg sandwich              $8.95", "Sales tax 8.875%          $1.62", "TOTAL                    $19.82", "Visa **** 4242"],
 "receipt-taxi.png": ["CITY CABS SAN FRANCISCO", "Trip 12/26/2026 09:10 AM", "Mission St -> SFO Terminal 2", "Distance 14.1 mi", "Fare                     $48.60",
                      "Airport fee               $5.50", "Tip                       $9.00", "TOTAL                    $63.10", "Purpose: client meeting"],
 "receipt-books.png": ["PAGES & CO. BOOKSELLERS", "12/27/2026  04:05 PM", "Designing ML Systems     $54.99", "Rust in Action           $49.99",
                       "Subtotal                $104.98", "Sales tax 8.875%          $9.32", "TOTAL                   $114.30", "Amex ****1881"],
 "receipt-grocery.png": ["FRESHMART GROCERY", "12/28/2026 07:22 PM", "Milk 1 gal                $4.29", "Eggs (12)                 $3.99",
                         "Basmati rice 10 lb       $14.49", "Apples 3 lb               $5.97", "Christmas cookies         $6.50", "TOTAL                    $35.24", "Debit **** 0071"],
 "receipt-pharmacy.png": ["WELLNESS PHARMACY", "12/28/2026 11:47 AM", "Vitamin D3               $12.99", "Hand sanitizer            $3.49",
                          "Bandages                  $4.79", "Sales tax                 $1.13", "TOTAL                    $22.40", "Cash"],
 "receipt-coworking.png": ["HIVE COWORKING", "Invoice 2026-1288  12/29/2026", "Day pass x3              $135.00", "Meeting room 2h           $90.00",
                           "Event space, half day  $1,150.00", "Sales tax 8.875%        $122.03", "TOTAL                 $1,497.03", "Billed to: Yabloko Labs"],
 "receipt-train.png": ["COASTLINE RAIL", "e-Ticket  4821 09735", "12/29/2026  San Francisco -> San Jose", "Train 416  Business  Seat 2C",
                       "Fare                     $28.00", "Booking fee               $2.00", "TOTAL                    $30.00", "Booked for: client workshop"],
 "receipt-hotel.png": ["HARBORVIEW INN SAN JOSE", "Folio 77821   12/29/2026 - 12/30/2026", "Room, 1 night           $189.00", "Occupancy tax 14%        $26.46",
                       "Breakfast                $18.00", "TOTAL                   $233.46", "Mastercard ****5520", "Guest: client workshop"],
}
f = ImageFont.load_default()
for name, lines in R.items():
    img = Image.new("RGB", (560, 50 + 30 * len(lines)), "#fffdf6"); d = ImageDraw.Draw(img)
    for i, line in enumerate(lines): d.text((22, 22 + 30 * i), line, fill="black", font=f)
    img.save(name)
