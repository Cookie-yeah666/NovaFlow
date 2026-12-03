from pydantic import BaseModel


class AuthUser(BaseModel):
    user_id: str
    username: str = ""
    name: str = "体验同学"
    display_name: str = "体验同学"
    role: str = "student"
    student_id: str | None = None
    email: str | None = None
    college: str | None = None
    major: str | None = None
    class_name: str | None = None
    cohort: str | None = None
    status: str | None = "active"
    anonymous: bool = True
    auth_source: str = "experience"
    school_code: str | None = None
    external_student_id: str | None = None

