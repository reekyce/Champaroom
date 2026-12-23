
import json

with open("app/static/lang/en.json", encoding="utf-8") as f:
    en = json.load(f)

with open("app/static/lang/kh.json", encoding="utf-8") as f:
    kh = json.load(f)


def compare_keys(en_data, kh_data, path=""):
    missing = []
    extra = []

    for key, value in en_data.items():
        current_path = f"{path}.{key}" if path else key

        if key not in kh_data:
            missing.append(current_path)
        elif isinstance(value, dict) and isinstance(kh_data[key], dict):
            m, e = compare_keys(value, kh_data[key], current_path)
            missing.extend(m)
            extra.extend(e)

    for key in kh_data:
        if key not in en_data:
            current_path = f"{path}.{key}" if path else key
            extra.append(current_path)

    return missing, extra


missing, extra = compare_keys(en, kh)

print("\n========== TRANSLATION CHECK ==========")

if not missing and not extra:
    print("SUCCESS: English and Khmer keys match!")
else:
    for key in missing:
        print(f"MISSING IN KHMER: {key}")

    for key in extra:
        print(f"EXTRA IN KHMER: {key}")

print("\n========== SUMMARY ==========")
print(f"Missing keys: {len(missing)}")
print(f"Extra keys: {len(extra)}")
