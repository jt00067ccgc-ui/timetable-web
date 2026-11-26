# Smart Class Scheduling

The website imports instructor and schedule Excel files, generates timetables, reports scheduling conflicts, and exports the results as Excel files in a ZIP archive.

## Project files

| File or folder | Purpose |
|---|---|
| `index.php` | Import files, configure room quantities, generate and view schedules |
| `login.php` | Create an account or sign in with email and password |
| `account.php` | Edit profile, deactivate, or delete an account |
| `admin.php` | Manage regular user account statuses (admin only) |
| `create_admin.php` | Securely create or promote an administrator from the local CLI |
| `history.php` | Review, reopen, download, or delete generated schedules |
| `settings.php` | Preview and save theme, font-size, and accent preferences |
| `api.php` | Backend actions used by the website |
| `config.php` | Python executable and genetic algorithm settings |
| `engine/` | Scheduling engine and Excel import/export code |
| `samples/` | Downloadable Excel templates |
| `storage/` | Private database, profile images, and generated schedules |

## Setup

1. Install XAMPP or another server with PHP 8+, Apache, and SQLite support.
2. Install Python 3.9 or later and add it to `PATH`.
3. Install Composer and the PHP dependencies from the project folder:

   ```text
   composer install
   ```

4. Install the Python dependencies:

   ```text
   cd engine
   pip install -r requirements.txt
   ```

5. Place the project folder in the web server's document root and start Apache.
6. Open `http://localhost/timetable-web/login.php` and create an account.

The initial configuration in `config.php` uses a population and generation count of 60 for faster runs. Set either value to `0` to use the engine's default parameters.

## Railway Free demo

The repository includes a Docker image for Railway. Create a Railway project from the GitHub repository and let Railway build the root `Dockerfile`. Add one volume mounted at `/var/www/html/storage`, then generate a Railway domain for the web service. The container listens on Railway's `PORT` value and serves the PHP app with its Python worker.

Railway's Free plan requires no credit card and includes $1 of usage each month, up to 0.5 GB RAM per service, and one 0.5 GB volume. Free services can sleep when idle and stop when the monthly usage credit is exhausted. This is for a demo with small schedules, not reliable production hosting. Keep one service instance because the app uses SQLite and local files. See Railway's [Free plan limits](https://docs.railway.com/pricing/free-plan).

## Create an administrator

From the project folder, run `php create_admin.php` in a local terminal. Enter the administrator email, name, and a password of at least 12 characters when prompted. The password is hashed before it is saved. If the email already belongs to an account, type `PROMOTE` to convert that account to an administrator and set its password.

Administrators can edit their own profile and display settings. The **User Management** page lists account roles and statuses. Admin accounts are protected from status changes in that page.

## Create an account

Choose **Create account** and provide a first name, last name, email address, and password. A profile photo is optional. Registration uses email and password without email verification. Profile details can be changed from the Account page.

## Forgot password

Select **Forgot password?** on the sign-in page to request a six-digit code. The code is sent to the account email, expires after 10 minutes, and allows up to five verification attempts.

To enable delivery through Gmail, enable 2-Step Verification on the sender Google account and create a Google App Password. Configure these environment variables for the web server:

- `SCS_SMTP_USERNAME`: the sender's Gmail address.
- `SCS_SMTP_PASSWORD`: the sender's 16-character Google App Password (not the normal Gmail password).

On Windows, set them in the environment used by Apache/PHP, then restart Apache. Never put the App Password in application code or share it in chat. The sender account can send reset codes to any registered user's email.

## Prepare the Excel files

### Instructor preference file

Use one sheet with one row per instructor:

| Instructor | Can Teach | Preferred Days |
|---|---|---|
| Mr Cruz | BA101, BA102, GE101 | Mon, Wed, Fri |

- **Can Teach**: comma-separated subject codes the instructor can teach.
- **Preferred Days** (optional): `Mon`, `Tue`, `Wed`, `Thu`, `Fri`, and `Sat`.

### Schedule files

- The file name is used as the program name (for example, `BA.xlsx`).
- Each sheet represents a year level (for example, `1st Year`).
- Include `Section`, `Subject Code`, `Description`, `Duration Hours`, and `Room Type` columns. `Section` and `Description` are optional.
- **Duration Hours** must be 1, 1.5, 2, 3, 4, 5, or 6.
- **Room Type** supports `Lecture` or `Lecture Room`, `Computer Laboratory (ComLab)`, `Science Lab (SciLab)`, and `Gym`. You can also use any custom room type in this column. Custom type names are preserved. Blank room types default to `Lecture`.
- `Online` and `Virtual` are treated as `Lecture`.
- You can upload multiple schedule files.

Templates are available from the Import card. Files must be `.xlsx` workbooks.

## Generate a schedule

1. Upload the instructor preference file and one or more schedule files.
2. The website reads the room types from the schedules. Enter the number of available rooms for each type. Custom types are included when they appear in the Excel `Room Type` column.
3. Select **Generate schedule**. Use **Stop and use the best result so far** to stop a long run.
4. Review the results and any unscheduled subjects or conflicts.
5. Select a section, instructor, or room to view its timetable.
6. Download all schedules and the conflict report as a ZIP, or download the conflict report separately.

The first schedule generation per account is free. Each later generation costs ₱150. The payment panel displays GCash and Maya graphics, but no real payment is processed.

## Account and account status

The Account page shows your name, email address, and membership date. Select **Edit profile** to update your first name, last name, or profile photo. Regular users can also deactivate or delete their account.

Deactivation signs the user out and can be reversed by an administrator. Deletion anonymizes personal profile details, removes the profile photo and display preferences, and permanently blocks sign-in. Schedule records are retained, and deleted accounts remain listed as **Deleted** in User Management.

## Schedule history

Open **History** in the sidebar to review previous schedules. Completed schedules can be reopened or downloaded as a ZIP; any entry can be deleted.

## Display settings and help

Regular users can use the sidebar to move between Generate Schedule, Account, History, and Settings. Administrators see Account, User Management, and Settings. On desktop, the sidebar keeps its collapsed or expanded state while you move between pages. On smaller screens, use the menu button to open or close it.

In Settings, choose Light or Dark mode, a font size, and an accent color. Changes appear only in the **Live Overview** until you select **Save settings**. Saved preferences are per-account and remain in effect after signing out and signing in again. Accent choices include teal, blue, violet, rose, amber, green, indigo, orange, slate, and cyan.

Select the floating **?** button to open the quick guide. In the timetable viewer, select **Full Screen** to enlarge the schedule, then **Minimize** to return to the page.

## Troubleshooting

| Problem | Solution |
|---|---|
| Python does not start | Confirm Python is on `PATH`. If needed, set `PYTHON_BIN` in `config.php` to the full executable path. |
| Python dependency error | Run `pip install -r engine/requirements.txt`. |
| Excel file is rejected | Save it as an Excel Workbook (`.xlsx`) and check that it contains the expected columns. |
| Upload is too large | Increase `upload_max_filesize` and `post_max_size` in `php.ini`, then restart Apache. |
| A subject is unscheduled | Check that an eligible instructor lists its subject code in `Can Teach`, and that at least one room of the required type is available. |
| Schedule generation is slow | Reduce `GA_POPULATION` or `GA_GENERATIONS` in `config.php`, or stop the run and use its best result so far. |
