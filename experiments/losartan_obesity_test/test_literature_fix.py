
import re

DRUG = "losartan"

claim = (
    "A systematic review suggests that metformin and losartan "
    "have appreciable evidence in specific populations for "
    "preventing diabetes, including obese patients."
)

quote = (
    "Metformin and troglitazone have appreciable evidence "
    "in specific populations, and orlistat and acarbose "
    "have slightly less evidence among obese patients, "
    "for preventing diabetes."
)


def contains_exact_drug(text, drug):
    pattern = rf"\b{re.escape(drug.lower())}\b"
    return bool(re.search(pattern, text.lower()))


print("CLAIM:")
print(claim)

print("\nSUPPORTING QUOTE:")
print(quote)

print("\nDRUG CHECK:")
print("Claim mentions Losartan:", contains_exact_drug(claim, DRUG))
print("Quote mentions Losartan:", contains_exact_drug(quote, DRUG))

if contains_exact_drug(claim, DRUG) and not contains_exact_drug(quote, DRUG):
    print("\nRESULT: Drug identity not established by the quote.")
    print("Do not accept this quote as sufficient support for the Losartan claim.")
else:
    print("\nRESULT: Further semantic validation required.")
