from .user import User
from .address import Address, user_address
from .profile import Profile, Qualification, user_qualification
from .access import Permission, Role, Region, Site, AuditLog, PasswordResetOTP, role_permission, user_permission
from .asset import Asset, AssetHistory, FaultReport, AssetRequest
from .operations import (
    Visitor, MicroTeachingSlot, MicroTeachingBooking, MicroTeachingBookingHistory,
    StudentOTP, Enquiry, EnquiryUpdate, AttendanceRecord, OffsiteRequest,
)
from .events import Event, EventDocument, EventAsset, Task, TaskUpdate
from .settings import AppSetting
from .storage import StoredFile, StorageMonth

# exporting all the module for flask migrate to detect them
__all__ = [
    "User", "Address", "user_address", "Profile", "Qualification", "user_qualification",
    "Permission", "Role", "Region", "Site", "AuditLog", "PasswordResetOTP", "role_permission", "user_permission",
    "Asset", "AssetHistory", "FaultReport", "AssetRequest",
    "Visitor", "MicroTeachingSlot", "MicroTeachingBooking", "MicroTeachingBookingHistory",
    "StudentOTP", "Enquiry", "EnquiryUpdate", "AttendanceRecord", "OffsiteRequest",
    "Event", "EventDocument", "EventAsset", "Task", "TaskUpdate", "AppSetting",
    "StoredFile", "StorageMonth",
]
