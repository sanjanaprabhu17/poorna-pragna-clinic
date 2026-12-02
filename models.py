"""Object-Oriented Domain Models & Error Handling for Poorna Pragna Medical & Neuro Centre."""

from werkzeug.security import check_password_hash


class ClinicError(Exception):
    """Base domain exception for clinic operations."""


class BookingConflictError(ClinicError):
    """Raised when an appointment slot violates schedule or double-booking rules."""


class User:
    """Base user class encapsulating shared identity and password verification."""

    role = "user"

    def __init__(self, user_id: int, name: str, email: str, password_hash: str):
        self.id = user_id
        self.name = name
        self.email = email
        self._password_hash = password_hash

    def verify_password(self, raw_password: str) -> bool:
        return check_password_hash(self._password_hash, raw_password)

    def dashboard_endpoint(self) -> str:
        return "index"


class Patient(User):
    role = "patient"

    def __init__(self, user_id: int, name: str, email: str, password_hash: str, phone: str, age: int, gender: str):
        super().__init__(user_id, name, email, password_hash)
        self.phone = phone
        self.age = age
        self.gender = gender

    def dashboard_endpoint(self) -> str:
        return "patient_dashboard"


class Doctor(User):
    role = "doctor"

    def __init__(self, user_id: int, name: str, email: str, password_hash: str, specialization: str, qualification: str):
        super().__init__(user_id, name, email, password_hash)
        self.specialization = specialization
        self.qualification = qualification

    def dashboard_endpoint(self) -> str:
        return "doctor_dashboard"


class Admin(User):
    role = "admin"

    def dashboard_endpoint(self) -> str:
        return "admin_dashboard"


def build_user_from_row(role: str, row) -> User:
    """Factory function returning the appropriate User subclass for a database row."""
    if role == "patient":
        return Patient(row["id"], row["name"], row["email"], row["password_hash"], row["phone"], row["age"], row["gender"])
    if role == "doctor":
        return Doctor(row["id"], row["name"], row["email"], row["password_hash"], row["specialization"], row["qualification"])
    if role == "admin":
        return Admin(row["id"], row["name"], row["email"], row["password_hash"])
    raise ClinicError(f"Unsupported role: {role}")
