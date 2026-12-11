# RGUKT Placement Preparation Portal - Home Page

This frontend is designed from the uploaded reference screenshot's layout:
cream placement banner, university branding, large heading on the left,
student image on the right, red accent color, and simple university-style
navigation.

## Run in VS Code

### Live Server
1. Open this folder in VS Code.
2. Install the `Live Server` extension.
3. Right-click `index.html`.
4. Choose `Open with Live Server`.

### Ubuntu terminal
```bash
cd RGUKT_Placement_Homepage
python3 -m http.server 5500
```
Then visit:
http://localhost:5500

## Included
- index.html
- style.css
- login.html
- register.html
- assets/students.jpg

The login/registration screens are frontend starters. Connect them to your
Flask + MySQL + OTP backend for real authentication.

## How to add/replace the RGUKT logo

1. Create/open the `assets` folder.
2. Copy your logo image into it.
3. Name the image `rgukt-logo.png`.
4. In `index.html`, find:
   `<div class="brand-mark">R</div>`
5. Replace it with:
   `<div class="brand-mark"><img src="assets/rgukt-logo.png" alt="RGUKT Logo"></div>`
6. In `style.css`, make sure `.brand-mark img` has `width:100%`, `height:100%`, and `object-fit:contain`.
7. Save all files and refresh the browser.

The supplied project already contains the logo and these changes.
