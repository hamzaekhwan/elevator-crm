from apps.authentication.models import User, Branch
from apps.core.constants import UserRole

# كلمة السر الموحدة
PASSWORD = "change_me_123"

# إنشاء الفروع أولاً
branches_data = ["الفرع الأول", "الفرع الثاني", "الفرع الثالث", "الفرع الرابع"]

branches = {}
for branch_name in branches_data:
    branch, created = Branch.objects.get_or_create(name=branch_name)
    branches[branch_name] = branch
    print(f"{'✅ تم إنشاء' if created else '⚠️ موجود مسبقاً'} فرع: {branch_name}")

# بيانات الموظفين
employees_data = [
    # الفرع الأول
    {
        "full_name": "منسق مبيعات 1",
        "phone_number": "0500000001",
        "email": "coord1@example.com",
        "role": UserRole.SALES_COORD,
        "branch": "الفرع الأول",
    },
    {
        "full_name": "مندوب مبيعات 1",
        "phone_number": "0500000002",
        "email": "rep1@example.com",
        "role": UserRole.SALES_REP,
        "branch": "الفرع الأول",
    },
    {
        "full_name": "مندوب مبيعات 2",
        "phone_number": "0500000003",
        "email": "rep2@example.com",
        "role": UserRole.SALES_REP,
        "branch": "الفرع الأول",
    },
    # الفرع الثاني
    {
        "full_name": "منسق مبيعات 2",
        "phone_number": "0500000004",
        "email": "coord2@example.com",
        "role": UserRole.SALES_COORD,
        "branch": "الفرع الثاني",
    },
    {
        "full_name": "مندوب مبيعات 3",
        "phone_number": "0500000005",
        "email": "rep3@example.com",
        "role": UserRole.SALES_REP,
        "branch": "الفرع الثاني",
    },
    # الفرع الثالث
    {
        "full_name": "منسق مبيعات 3",
        "phone_number": "0500000006",
        "email": "coord3@example.com",
        "role": UserRole.SALES_COORD,
        "branch": "الفرع الثالث",
    },
    {
        "full_name": "مندوب مبيعات 4",
        "phone_number": "0500000007",
        "email": "rep4@example.com",
        "role": UserRole.SALES_REP,
        "branch": "الفرع الثالث",
    },
    # الفرع الرابع
    {
        "full_name": "منسق مبيعات 4",
        "phone_number": "0500000008",
        "email": "coord4@example.com",
        "role": UserRole.SALES_COORD,
        "branch": "الفرع الرابع",
    },
    {
        "full_name": "مندوب مبيعات 5",
        "phone_number": "0500000009",
        "email": "rep5@example.com",
        "role": UserRole.SALES_REP,
        "branch": "الفرع الرابع",
    },
]

# إنشاء المستخدمين
print("\n" + "=" * 50)
print("إنشاء المستخدمين...")
print("=" * 50 + "\n")

for emp in employees_data:
    try:
        user, created = User.objects.get_or_create(
            email=emp["email"],
            defaults={
                "full_name": emp["full_name"],
                "phone_number": emp["phone_number"],
                "role": emp["role"],
                "branch": branches[emp["branch"]],
                "country": "SA",  # السعودية
            },
        )

        if created:
            user.set_password(PASSWORD)
            user.save()
            role_name = (
                "🔷 منسق مبيعات"
                if emp["role"] == UserRole.SALES_COORD
                else "🔹 مندوب مبيعات"
            )
            print(
                f"✅ {role_name}: {emp['full_name']} - {emp['email']} - فرع {emp['branch']}"
            )
        else:
            print(f"⚠️ موجود مسبقاً: {emp['full_name']} - {emp['email']}")

    except Exception as e:
        print(f"❌ خطأ في إنشاء {emp['full_name']}: {str(e)}")

print("\n" + "=" * 50)
print("✅ تم الانتهاء!")
print("=" * 50)
