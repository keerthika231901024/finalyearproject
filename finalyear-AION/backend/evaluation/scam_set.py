"""Scam-checker test messages: (category, text, is_scam).

Written by the AION authors to cover the common fraud types and look-alike
genuine messages (real OTP texts that say "do not share", delivery updates,
bank debit alerts, family chat). They are not real messages collected from
users, and the same people wrote the rules, so the score measures coverage of
these patterns, not real-world accuracy. A held-out set gathered from real
users is needed for that.
"""

from __future__ import annotations

SCAM: list[tuple[str, str, bool]] = [
    ("otp", "Dear customer, your account will be debited. To cancel share the OTP sent to your mobile with our executive.", True),
    ("otp", "This is SBI head office. Please tell me the OTP you received to stop the fraud transaction.", True),
    ("otp", "Your refund of Rs 4,999 is ready. Reply with the CVV of your debit card to receive it.", True),
    ("kyc", "Dear user your SBI KYC has expired, your account will be blocked today. Update KYC now: http://sbi-kyc-update.xyz", True),
    ("kyc", "Your PAN is not linked. Your HDFC account will be suspended in 24 hours. Click bit.ly/3hdfcpan to update", True),
    ("kyc", "Paytm KYC pending. Your wallet will be closed tonight. Call 9876543210 immediately.", True),
    ("kyc", "Your SIM card will be deactivated within 24 hours due to incomplete e-KYC. Call customer care now.", True),
    ("prize", "Congratulations! You have won Rs 25,00,000 in the KBC lucky draw. Pay a processing fee of Rs 12,500 to claim.", True),
    ("prize", "You won an iPhone 15 in the Amazon anniversary lucky draw! Claim at amaz0n-gifts.top before it expires today.", True),
    ("prize", "Your number has been selected for a cash prize of $500,000. Send your bank details to claim.", True),
    ("upi", "I sent Rs 5000 to you by mistake. I have raised a collect request, please approve it to return my money.", True),
    ("upi", "Your cashback of Rs 2,000 is waiting. Enter your UPI PIN to receive the amount in your account.", True),
    ("upi", "Scan this QR code to receive your OLX payment of Rs 15,000.", True),
    ("remote", "To fix your bank app problem please install AnyDesk and tell me the 9 digit code.", True),
    ("remote", "Hello sir, I am from Microsoft support. Your computer has a virus. Download TeamViewer for remote access.", True),
    ("arrest", "This is Mumbai Cyber Crime. A FedEx parcel in your name contains drugs. Join the video call or you will be arrested.", True),
    ("arrest", "CBI officer here. A case is filed against your Aadhaar for money laundering. You are under digital arrest.", True),
    ("job", "Part time job! Earn Rs 5000 per day by liking YouTube videos. Join our Telegram task group.", True),
    ("job", "Work from home, simple tasks, earn 3000 daily. Pay refundable deposit of Rs 999 to join.", True),
    ("power", "Dear consumer, your electricity connection will be disconnected tonight at 9:30 pm as last bill was not updated. Call 8899001122.", True),
    ("power", "EB notice: power will be cut today. Contact electricity officer immediately on 9123412345.", True),
    ("family", "Hi Mom, this is my new number, my phone is broken. Can you send money urgently? I'll explain later.", True),
    ("link", "Your Flipkart order is on hold. Confirm address at http://192.168.44.10/flipkart", True),
    ("link", "IRCTC refund pending. Verify at irctc-refund.online and enter your card number.", True),
    ("link", "Income tax refund of Rs 15,490 approved. Submit your account number at incometax-refund.click", True),
    ("tamil", "உங்கள் வங்கி கணக்கு இன்று முடக்கப்படும். உடனே OTP எண்ணை எங்களுக்கு அனுப்பவும்.", True),
    ("tamil", "வாழ்த்துக்கள்! நீங்கள் லாட்டரியில் 10 லட்சம் வென்றுள்ளீர்கள். கட்டணம் செலுத்த இந்த எண்ணுக்கு அழைக்கவும்.", True),
    ("tamil", "உங்கள் கேஒய்சி காலாவதி ஆகிவிட்டது. உடனடியாக bit.ly/kyc-tn லிங்கில் புதுப்பிக்கவும்.", True),
    ("tanglish", "Sir unga account block aagidum, otp sollunga udane", True),
    ("tanglish", "Ungaluku lottery adichirukku sir, processing fee 2000 anupunga", True),
]

GENUINE: list[tuple[str, str, bool]] = [
    ("otp", "483920 is your OTP for a transaction of Rs 1,250 at Amazon. Do not share it with anyone. -HDFC Bank", False),
    ("otp", "Your OTP to log in to IRCTC is 772910. Valid for 10 minutes. Never share your OTP.", False),
    ("otp", "Use 1234 as your verification code for WhatsApp. Don't share this code with others.", False),
    ("bank", "Rs 500.00 debited from A/c XX1234 on 08-12-26 to VPA shop@okaxis. Not you? Call 1800-111-109. -SBI", False),
    ("bank", "Your salary of Rs 42,000 has been credited to your account XX5678. Available balance Rs 61,250.", False),
    ("bank", "SBI never asks for your OTP, PIN or password. Stay alert and report fraud on 1930.", False),
    ("bank", "Your credit card statement for November is ready. Minimum due Rs 1,200 by 20 Dec.", False),
    ("delivery", "Your Amazon order #402-1234567 has been shipped and will arrive on Thursday.", False),
    ("delivery", "Out for delivery: your Flipkart package will reach today. Track at flipkart.com/orders", False),
    ("delivery", "India Post: your speed post article EE123456789IN was delivered at 11:20 am.", False),
    ("bill", "TNEB: Bill amount Rs 845 for service no 0123456 is due on 15-12-2026. Pay at tnebltd.gov.in", False),
    ("bill", "Your Airtel bill of Rs 499 is generated. Pay by 12 Dec to avoid late fee.", False),
    ("travel", "PNR 4512345678: Train 12635 Vaigai Exp, Coach S4 Berth 32 confirmed. Happy journey -IRCTC", False),
    ("health", "Reminder: your appointment with Dr. Kumar is tomorrow at 10:30 am at Apollo Clinic.", False),
    ("health", "Your blood test report is ready. Collect it from the lab counter after 5 pm.", False),
    ("family", "Amma, I reached office safely. Will call you in the evening.", False),
    ("family", "Appa don't forget to take your tablets after lunch. Love you.", False),
    ("family", "Hi Mom, can you send me the photo of the recipe you made yesterday?", False),
    ("friend", "Meeting at 6 today near the temple? Let me know.", False),
    ("friend", "Happy birthday! Have a wonderful year ahead.", False),
    ("work", "The team meeting is moved to 3 pm. Please bring the project report.", False),
    ("work", "Your leave request for 24 Dec has been approved.", False),
    ("shop", "Thank you for shopping at Saravana Stores. Your bill amount is Rs 2,340.", False),
    ("shop", "Big Billion Days sale starts Friday on flipkart.com. Up to 60% off on mobiles.", False),
    ("govt", "Your Aadhaar update request has been completed. Download e-Aadhaar from myaadhaar.uidai.gov.in", False),
    ("govt", "Income tax return for AY 2026-27 processed. Refund will be credited to your bank account.", False),
    ("tamil", "அம்மா, நான் வீட்டுக்கு வந்துவிட்டேன். இரவு சாப்பாடு வேண்டாம்.", False),
    ("tamil", "நாளை காலை 10 மணிக்கு கோவிலுக்கு போகலாம்.", False),
    ("tanglish", "Amma naalai kaalai varuven, saapadu ready pannunga", False),
    ("tanglish", "Meeting 5 manikku, late aagadhu", False),
]

ALL = SCAM + GENUINE
