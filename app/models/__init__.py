from .user import User
from .address import Address, user_address

# exporting all the module for flask migrate to detect them
__al__ = ["User", "Address", "user_addres"]