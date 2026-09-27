# Robots Manager - Project Documentation

## Project Overview
This is a Django REST API project for managing robots that automate tasks for Iranian university systems (Azad University). The system provides role-based access control, robot management, and execution tracking with Selenium-based web automation.

## Technology Stack
- Framework: Django 6.1.1 with Django REST Framework 3.18.1
- Authentication: JWT (djangorestframework-simplejwt 5.5.1)
- Database: SQLite3 (development)
- Web Automation: Selenium WebDriver
- Environment: python-dotenv for configuration

## Project Structure
robots_manager/
manage.py
robots_manager/          # Main project settings
  settings.py
  urls.py
  wsgi.py
  asgi.py
  __init__.py
user/                    # User management app
robot/                   # Robot management app
role/                    # Role-based access control app
robot_executions/        # Robot execution tracking app
robots_function/         # Selenium automation functions
  paziresh.py          # Paziresh (Admission) automation
  login_paziresh.py    # Legacy Paziresh login
  nezam.py             # Nezam (Military service) automation
  amozeshyar.py        # Amozeshyar (Educational assistant) automation
executions/              # Log files directory
.env                     # Environment variables
requirements.txt         # Python dependencies
db.sqlite3              # SQLite database

---

## Core Configuration

### Settings (robots_manager/settings.py)
- Base Directory: BASE_DIR = Path(__file__).resolve().parent.parent
- Environment: Loaded from .env file
- Secret Key: From SECRET_KEY env var
- Debug Mode: From DEBUG env var (default False)
- Allowed Hosts: From ALLOWED_HOSTS env var
- Custom User Model: user.User
- Installed Apps:
  - Django contrib apps (admin, auth, contenttypes, sessions, messages, staticfiles)
  - rest_framework
  - rest_framework_simplejwt
  - rest_framework_simplejwt.token_blacklist
  - user, robot, role, robot_executions
- REST Framework: JWT authentication only
- JWT Settings:
  - Access token lifetime: ACCESS_TOKEN_LIFETIME_MIN minutes
  - Refresh token lifetime: REFRESH_TOKEN_LIFETIME_DAYS days
  - Rotate refresh tokens: True
  - Blacklist after rotation: True
  - Algorithm: HS256
- Logging: Configured for robot executions with file handler at executions/global_log.log
- Database: SQLite3 at BASE_DIR / db.sqlite3
- Language: Persian (fa)
- Timezone: Asia/Tehran

### Environment Variables (.env)
SECRET_KEY=django-insecure-#@i+l@io*c=)hi@_dhx+p8+q(uz(++kiwy1e6(wqvy#-zz!re7
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
ACCESS_TOKEN_LIFETIME_MIN=15
REFRESH_TOKEN_LIFETIME_DAYS=7

### URLs (robots_manager/urls.py)
- /admin/ - Django admin
- /api/accounts/ - User API endpoints
- /api/roles/ - Role API endpoints
- /api/robots/ - Robot API endpoints
- /api/robots/execution/ - Robot execution API endpoints
- /api/token/ - JWT token obtain
- /api/token/refresh/ - JWT token refresh
- /api/token/verify/ - JWT token verify

---

## Apps

### 1. User App (user/)
#### Models (user/models.py)
class User(AbstractUser):
    Custom user model with roles
    roles = models.ManyToManyField(role.Role, blank=True)
    REQUIRED_FIELDS = []
- Extends Django AbstractUser
- Adds ManyToMany relationship with Role model
- No additional required fields

#### Serializers (user/serializers.py)
class UserSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = (id, username, email, first_name, last_name,
                  is_staff, is_superuser, is_active)
        read_only_fields = (id,)

#### Views (user/views.py)
class UserApiView(APIView):
    User operations API
    serializer_class = UserSerializer
    renderer_classes = [JSONRenderer, BrowsableAPIRenderer]
    
    def get(self, request, type=None):
        # type=logout -> logout user
        # default -> return current user info
    
    def logout(self, request):
        # Blacklists refresh token
    
    def post(self, request): pass  # Future: create user
    def put(self, request): pass   # Future: update user
    def delete(self, request): pass  # Future: delete user

#### URLs (user/urls.py)
- user/ - GET current user, POST create user
- user/<str:type>/ - GET logout (type=logout)

#### Admin (user/admin.py)
Custom UserAdmin with:
- List display: id, email, first_name, last_name, is_active, is_staff
- Search: email, first_name, last_name
- Filters: is_active, is_staff, is_superuser, roles, date_joined
- Fieldsets for permissions including roles

#### Migrations (user/migrations/0001_initial.py)
Creates User model with fields: id, password, last_login, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined, groups, user_permissions, roles (M2M to role.Role)

### 2. Robot App (robot/)

#### Models (robot/models.py)
class Form(models.Model):
    name = models.CharField(max_length=100)
    label = models.CharField(max_length=100)
    type = models.CharField(max_length=100)
    description = models.TextField(max_length=200)

class Type(models.Model):
    name = models.CharField(max_length=100)

class Robot(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField()
    type = models.ForeignKey(Type, on_delete=models.CASCADE)
    form_schema = models.ManyToManyField(Form, blank=True)
    execute_function = models.CharField(max_length=255)

#### Serializers (robot/serializers.py)
class FormSerializer(ModelSerializer):
    class Meta:
        model = Form
        fields = __all__

class RobotSerializer(ModelSerializer):
    class Meta:
        model = Robot
        fields = (name, description, execute_function)

#### Views (robot/views.py)
class RobotsView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        # Returns list of robots with user permissions
        pass

#### URLs (robot/urls.py)
- manage/ - GET all robots with permissions

#### Admin (robot/admin.py)
Registers Type, Form, Robot models

#### Migrations (robot/migrations/0001_initial.py)
Creates Form, Type, Robot models with relationships

### 3. Role App (role/)

#### Models (role/models.py)
class Role(models.Model):
    name = models.CharField(max_length=255)

class RobotPermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    robot = models.ForeignKey(robot.Robot, on_delete=models.CASCADE)
    can_execute = models.BooleanField(default=True)

#### Views (role/views.py)
Empty - placeholder

#### URLs (role/urls.py)
Empty urlpatterns

#### Admin (role/admin.py)
Registers Role, RobotPermission models

#### Migrations (role/migrations/0001_initial.py)
Creates Role and RobotPermission models with FK to robot.Robot

### 4. Robot Executions App (robot_executions/)

#### Models (robot_executions/models.py)
class RobotExecution(models.Model):
    STATUS_CHOICES = [
        (pending, Ready),
        (captcha, Captcha),
        (queued, Queued),
        (running, Running),
        (finished, Finished),
        (failed, Failed),
        (cancelled, Cancelled),
    ]
    robot = models.ForeignKey(robot.Robot, on_delete=models.CASCADE)
    user = models.ForeignKey(user.User, on_delete=models.CASCADE)
    inputs = models.JSONField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=pending)
    work_dir = models.CharField(max_length=500)
    process_pid = models.UUIDField(default=uuid.uuid4, unique=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    console_log = models.TextField(blank=True)
    
    def save(self, *args, **kwargs):
        # Creates work directory on first save
        pass

#### Serializers (robot_executions/serializers.py)
class RobotsExecutionsSerializer(ModelSerializer):
    class Meta:
        model = RobotExecution
        fields = (inputs, status, console_log)

#### Runtime (robot_executions/robots_runtime.py)
class RobotDriverRegistry:
    _drivers = {}
    
    @classmethod
    def set(cls, rid, driver): ...
    @classmethod
    def get(cls, rid): ...
    @classmethod
    def remove(cls, rid): ...  # Quits driver

#### Views (robot_executions/views.py)
class ManageRobotsView(APIView):
    robots_queue = []
    
    def post(self, request, req_type=start): ...
    def patch(self, request): ...
    def queue_event(self, event, event_type): ...
    def check_queue_event(self, event): ...
    def setup_robot_logger(self, robot_name, work_dir): ...
    def run_robot(self, event, logger): ...
    def paziresh_robot(self, event, logger): ...
    def save_captcha(self, rid): ...

#### URLs (robot_executions/urls.py)
- / - POST start, PATCH captcha
- <str:req_type>/ - POST with req_type parameter

---

## Robot Functions (robots_function/)

### paziresh.py
Main automation for Paziresh (Admission) system at paziresh.azmoon.iau.ir

Key Functions:
- enter_date(driver, username, password, captcha, download_dir, target_dir, mid_year)
- get_data_stds(driver, download_dir, target_dir)
- get_data(driver, national_code, download_dir, target_dir)
- download_file(driver, national_code, download_dir, target_dir, prefix)
- move_and_rename_latest_file(...)
- chose_filter(driver, mid_year)
- wait_untile_page_load(driver)
- get_current_page(driver), go_next_page(driver), go_previous_page(driver)
- search_student_number(student_number, file_path)
- append_to_csv(file_path, row_data)
- create_dir(target_dir)

Data Fields Extracted: 40+ fields including student number, name, national code, birth date, address, phone, email, diploma info, grades, etc.

### nezam.py
Automation for Nezam (Military Service) system

Key Functions:
- find_std_with_request_type(driver, start_date, end_date, download_dir, target_path_move)
- find_std_with_national_number(driver, meliCode, download_dir, target_path_move)
- enter_input_for_req(driver, start_date, end_date)
- search(driver)
- download_rows(driver, download_dir, target_path_move)
- process_downloaded_file(download_dir, new_name, target_dir)
- check_exist(file_path, data), add_to_csv(file_path, data), check_data_in_csv(file_path, data)

### amozeshyar.py
Large automation module for Amozeshyar (Educational Assistant) system at edun.iau.ac.ir

Data Constants:
- course_codes: 100+ course/group codes
- engineering_codes: Engineering course codes
- shenase_sazman_codes: Organization identification codes
- group_names: Persian group names
- student_states: 200+ student status codes with descriptions
- education_levels: Education level codes (DISMASTER, DISBACHELOR, TECHNICIAN, etc.)
- shive_amoozesh: Education mode codes
- days: Day codes
- terms: Term/semester codes
- faculty_codes: Faculty codes
- authorized_types: Authorization type codes

Key Functions:
- send_mail(receiver_email, body_text)
- merge_CSV(folder_path), merge_excel_files(...), convert_csv_to_xlsx(...)
- read_excel(file_path), is_valid_excel(file_path)
- log_downloaded_file(...), write_to_excel(...)
- chk_eskal(driver, folder_path)
- enter_shive(driver, folder_path)
- enter_nezam(driver, folder_path)
- aggregation_user(driver)
- eshkal_dar(driver, excel_path, eshkal_type, nimsal, start_date, end_date)
- enter_eshkal(driver, folder_path)
- close_popup(driver)
- enter_eshkal_etmam_saghf(...)

### login_paziresh.py
Legacy class-based Paziresh automation (older version with Qt references)

---

## Database Schema Summary

### Tables
1. user_user (Custom User)
   - id, password, last_login, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined
   - M2M: groups, user_permissions, roles

2. robot_form
   - id, name, label, type, description

3. robot_type
   - id, name

4. robot_robot
   - id, name, description, execute_function, type_id (FK)
   - M2M: form_schema

5. role_role
   - id, name

6. role_robotpermission
   - id, can_execute, robot_id (FK), role_id (FK)

7. robot_executions_robotexecution
   - id, inputs (JSON), status, work_dir, process_pid (UUID), started_at, finished_at, console_log
   - FK: robot_id, user_id

---

## API Endpoints Summary

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/token/ | Obtain JWT token pair |
| POST | /api/token/refresh/ | Refresh access token |
| POST | /api/token/verify/ | Verify token |
| GET | /api/accounts/user/ | Get current user info |
| GET | /api/accounts/user/logout/ | Logout (blacklist refresh token) |
| GET | /api/robots/manage/ | List all robots with user permissions |
| POST | /api/robots/execution/ | Start robot execution |
| POST | /api/robots/execution/captcha/ | Submit captcha |
| PATCH | /api/robots/execution/ | Submit captcha for execution |

---

## Robot Execution Flow

1. User initiates execution via POST to /api/robots/execution/ with rid (robot ID)
2. RobotExecution created with status pending, added to in-memory queue
3. Queue processor checks capacity (max 2 concurrent)
4. Status changes to captcha for Paziresh robot
5. Chrome driver launched with custom profile, navigates to target site
6. Driver stored in RobotDriverRegistry keyed by execution ID
7. User submits captcha via PATCH to /api/robots/execution/ with pk and captcha
8. Automation continues with credentials + captcha
9. Data extracted and saved to execution work directory
10. Status updated to finished/failed

---

## Key Implementation Details

### Concurrency Control
- In-memory queue in ManageRobotsView.robots_queue
- Maximum 2 concurrent executions (check_queue_event)
- Per-execution Chrome profiles in isolated directories

### File Organization
- Each execution gets unique directory: executions/<process_pid>/
- Subdirectories: downloads/, chrome_profiles/
- Logs: executions/global_log.log (global), executions/<pid>/robot.log (per-execution)

### Selenium Configuration
- Chrome with custom user-data-dir per execution
- Download directory configured
- RotatingFileHandler for logs (5MB, 3 backups)
- Explicit waits with WebDriverWait

### Security
- JWT authentication required for all API endpoints
- Role-based permissions via RobotPermission model
- Refresh token blacklisting on logout
- Environment variables for secrets

---

## Requirements (requirements.txt)
asgiref==3.12.1
Django==6.1.1
djangorestframework==3.18.1
djangorestframework_simplejwt==5.5.1
PyJWT==2.15.0
python-dotenv==1.2.3
sqlparse==0.6.0
tzdata==2026.4

---

## Known Issues / TODOs

1. Incomplete implementations: UserApiView post/put/delete are pass
2. Empty views: role/views.py has no implementation
3. Hardcoded values: Paziresh URL, mid-year (4031), download paths
4. No error handling: Many Selenium operations lack proper error handling
5. Memory leak risk: RobotDriverRegistry never cleaned up automatically
6. Queue not persistent: In-memory queue lost on restart
7. No tests: All test files are empty
8. Legacy code: login_paziresh.py references Qt (QMessageBox) but not used
9. Large amozeshyar.py: 1700+ lines with many hardcoded XPaths and codes

---

## Development Setup

`ash
# Create virtual environment
virtualenv .venv

# Activate and install dependencies
.venv\Scripts\pip.exe install -r requirements.txt

# Run migrations
.venv\Scripts\python.exe manage.py migrate

# Create superuser
.venv\Scripts\python.exe manage.py createsuperuser

# Run server
.venv\Scripts\python.exe manage.py runserver
`

---

## Notes

- The system is designed for Persian/Farsi language (fa locale, Asia/Tehran timezone)
- Targets Iranian university systems (Azad University - IAU)
- Uses Selenium for web scraping/automation of legacy web systems
- Robot functions are tightly coupled to specific website structures (brittle XPaths)
- Consider migrating to async task queue (Celery) for production use
