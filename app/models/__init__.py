from .user import User
from .address import Address, user_address
from .profile import Profile, Qualification, user_qualification

# exporting all the module for flask migrate to detect them
__all__ = ["User", "Address", "user_address", "Profile", "Qualification","user_qualification"]