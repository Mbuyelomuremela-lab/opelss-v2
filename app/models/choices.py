"""Choice lists shared by models, forms, filters and exports.

Each list holds (value, label) pairs. Values are stored in the database,
labels are shown to people.
"""

# A teacher centre, e-learning lab and support hub are one kind of place with three names.
# Centres and regional offices fall under a region; HQ is not under any region.
SITE_TYPES = [
    ("centre", "Teacher Centre / e-Learning Lab / Support Hub"),
    ("regional_office", "Regional Office"),
    ("hq", "Headquarters"),
]
SITE_TYPES_SHORT = {"centre": "Centre / Lab / Hub", "regional_office": "Regional Office", "hq": "Headquarters"}

# ---------------------------------------------------------------- off-site work (location and time checks paused)
OFFSITE_REASONS = [
    ("workshop", "Workshop"),
    ("training", "Training"),
    ("event", "Event / campaign"),
    ("meeting", "Meeting"),
    ("site_visit", "Visit to another site"),
    ("other", "Other"),
]
OFFSITE_STATUSES = [
    ("pending", "Pending approval"),
    ("approved", "Approved"),
    ("declined", "Declined"),
    ("cancelled", "Cancelled"),
    ("ended", "Ended early"),
]
OFFSITE_MAX_DAYS = 31

PROVINCES = [
    ("EC", "Eastern Cape"), ("FS", "Free State"), ("GP", "Gauteng"),
    ("KZN", "KwaZulu-Natal"), ("LP", "Limpopo"), ("MP", "Mpumalanga"),
    ("NC", "Northern Cape"), ("NW", "North West"), ("WC", "Western Cape"),
]

# ---------------------------------------------------------------- assets
ASSET_CLASSES = [
    ("equipment", "Equipment & Furniture"),
    ("facility", "Facility / Venue"),
]

ASSET_CATEGORIES = [
    # equipment
    ("laptop", "Laptop", "equipment"),
    ("desktop", "Desktop Computer", "equipment"),
    ("printer", "Printer", "equipment"),
    ("projector", "Projector", "equipment"),
    ("ups", "UPS", "equipment"),
    ("smart_board", "Smart Board", "equipment"),
    ("tv", "Television", "equipment"),
    ("router", "Router / Network Device", "equipment"),
    ("air_conditioner", "Air Conditioner", "equipment"),
    ("table", "Table", "furniture"),
    ("chair", "Chair", "furniture"),
    ("other_equipment", "Other Equipment", "equipment"),
    # facility / venue
    ("lighting", "Lighting", "facility"),
    ("roof", "Roof", "facility"),
    ("ceiling", "Ceiling", "facility"),
    ("hvac", "HVAC System", "facility"),
    ("ablution", "Ablution Facilities", "facility"),
    ("electrical_outlet", "Electrical Outlets / Plugs", "facility"),
    ("plumbing", "Plumbing", "facility"),
    ("doors_windows", "Doors & Windows", "facility"),
    ("security", "Security (locks, alarms, burglar bars)", "facility"),
    ("other_facility", "Other Facility Item", "facility"),
]

ASSET_CONDITIONS = [
    ("new", "New"),
    ("good", "Good"),
    ("fair", "Fair"),
    ("poor", "Poor"),
    ("damaged", "Damaged"),
    ("non_functional", "Non-functional"),
]

ASSET_STATUSES = [
    ("available", "Available"),
    ("in_use", "In use (office)"),
    ("on_loan", "On loan (outside office)"),
    ("booked", "Booked for event"),
    ("under_repair", "Under repair"),
    ("missing", "Missing"),
    ("written_off", "Written off"),
]

FAULT_SEVERITIES = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
FAULT_STATUSES = [
    ("open", "Open"),
    ("acknowledged", "Acknowledged"),
    ("in_progress", "In progress"),
    ("resolved", "Resolved"),
    ("closed", "Closed"),
]

ASSET_REQUEST_STATUSES = [
    ("pending", "Pending review"),
    ("approved", "Approved"),
    ("declined", "Declined"),
    ("returned", "Returned"),
    ("cancelled", "Cancelled"),
]

# ---------------------------------------------------------------- visitors
VISITOR_TYPES = [
    ("educator", "Educator"),
    ("unisa_student", "UNISA Student"),
    ("high_school_learner", "High School Learner"),
    ("primary_school_learner", "Primary School Learner"),
    ("other", "Other"),
]

VISIT_PURPOSES = [
    ("workshop", "Workshop"),
    ("training", "Training"),
    ("event", "Event"),
    ("academic_visit", "Academic visit / assignments"),
    ("afterschool", "After-school classes"),
    ("registration", "Registration"),
    ("application", "Application"),
    ("computer_use", "Use a computer"),
    ("internet_access", "Access the internet"),
    ("micro_teaching", "Micro-teaching lesson"),
    ("enquiry", "Enquiry / support"),
    ("other", "Other"),
]

# ---------------------------------------------------------------- micro-teaching
BOOKING_STATUSES = [
    ("awaiting", "Awaiting attendance"),
    ("attended", "Attended"),
    ("absent", "Absent"),
    ("cancelled", "Cancelled"),
]
MAX_RESCHEDULES_AFTER_ABSENCE = 3

# how a micro-teaching lesson is delivered
LESSON_MODES = [
    ("physical", "At the venue"),
    ("online", "Online (Microsoft Teams)"),
]

# ---------------------------------------------------------------- enquiries
ENQUIRY_CATEGORIES = [
    ("registration", "Registration"),
    ("application", "Application"),
    ("mylife_myunisa", "myLife / myUnisa access"),
    ("assessment", "Assignments & exams"),
    ("micro_teaching", "Micro-teaching"),
    ("finance", "Finance / NSFAS"),
    ("technical", "Technical support"),
    ("other", "Other"),
]
ENQUIRY_STATUSES = [
    ("open", "Open"),
    ("assigned", "Assigned"),
    ("in_progress", "In progress"),
    ("resolved", "Resolved"),
    ("closed", "Closed"),
]
ENQUIRY_PRIORITIES = [("low", "Low"), ("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")]

# ---------------------------------------------------------------- events
EVENT_TYPES = [("event", "Event"), ("campaign", "Campaign")]
EVENT_STATUSES = [
    ("draft", "Draft"),
    ("submitted", "Awaiting approval"),
    ("approved", "Approved"),
    ("declined", "Declined"),
    ("in_progress", "In progress"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
]
EVENT_DOC_KINDS = [
    ("plan", "Event / campaign plan"),
    ("budget", "Budget"),
    ("report", "Post-event report"),
    ("supporting", "Supporting document"),
    ("media", "Photos / media"),
]
TASK_STATUSES = [
    ("todo", "To do"),
    ("in_progress", "In progress"),
    ("blocked", "Blocked"),
    ("done", "Done"),
]
TASK_PRIORITIES = [("low", "Low"), ("normal", "Normal"), ("high", "High")]

# ---------------------------------------------------------------- attendance
EARLY_KNOCK_OFF = (15, 45)  # clocking out before 15:45 needs a reason

ADDRESS_TYPES = [("residential", "Residential"), ("postal", "Postal")]


def label(choices, value):
    """Return the human label for a stored value."""
    for item in choices:
        if item[0] == value:
            return item[1]
    return value or "—"


def values(choices):
    return [c[0] for c in choices]
