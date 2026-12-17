"""Write eval/sample/handbook.pdf, a small made-up document the eval questions are written against."""
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

PAGES = [
    ["Orchard Lane Library Handbook - Borrowing",
     "Members may borrow up to 8 items at a time. The standard loan period is 21 days.",
     "Each item can be renewed twice, unless another member has reserved it.",
     "Overdue items cost 15 pence per day, to a maximum fine of 6 pounds per item.",
     "Children under 12 may borrow up to 4 items and never pay overdue fines."],
    ["Orchard Lane Library Handbook - Opening Hours and Rooms",
     "The library opens at 9:30 on weekdays and closes at 18:00, except Thursday when it closes at 20:00.",
     "On Saturdays the library is open from 10:00 to 14:00 and it is closed on Sundays.",
     "The quiet study room on the second floor seats 24 people and cannot be booked in advance.",
     "The meeting room holds 12 people and costs 10 pounds per hour for non members."],
    ["Orchard Lane Library Handbook - Digital Services",
     "Members can borrow e-books through the Orchard app, with a limit of 5 e-books at a time.",
     "E-book loans last 14 days and cannot be renewed.",
     "Public computers allow sessions of 60 minutes and printing costs 10 pence per black and white page.",
     "Wi-Fi is free for members and the network name is OrchardGuest."],
]

if __name__ == "__main__":
    os.makedirs("eval/sample", exist_ok=True)
    c = canvas.Canvas("eval/sample/handbook.pdf", pagesize=A4)
    c.setTitle("Orchard Lane Library Handbook")
    for lines in PAGES:
        y = 780
        for line in lines:
            c.drawString(50, y, line)
            y -= 24
        c.showPage()
    c.save()
