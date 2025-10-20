import os
import time
import json
import base64
import requests
from seleniumbase import SB
from selenium.webdriver.common.action_chains import ActionChains
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
CARD_NUMBER = os.getenv("CARD_NUMBER", "1234567890123456")
EXPIRY_DATE = os.getenv("EXPIRY_DATE", "12/25")
SECURITY_CODE = os.getenv("SECURITY_CODE", "123")
TWOCAPTCHA_API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "your-2captcha-api-key-here")
PROXY = os.getenv("PROXY", "your-proxy-here")
VANILLA_URL = "https://balance.vanillagift.com/"

# 2captcha API endpoints
TWOCAPTCHA_CREATE_TASK_URL = "https://api.2captcha.com/createTask"
TWOCAPTCHA_GET_RESULT_URL = "https://api.2captcha.com/getTaskResult"

# Global state
hcaptcha_solving = False
hcaptcha_checkbox_clicked = False

def solve_hcaptcha_with_2captcha(sb):
    """Solve hCaptcha challenge using 2captcha Coordinates API"""
    global hcaptcha_solving
    
    if hcaptcha_solving:
        print("⚠️ Already solving hCaptcha challenge, skipping...")
        return False
    
    hcaptcha_solving = True
    print("🤖 Solving hCaptcha with 2captcha...")
    
    try:
        # Wait for challenge iframe
        print("⏳ Waiting for hCaptcha challenge iframe...")
        time.sleep(5)
        
        if not sb.is_element_present("iframe[title='Main content of the hCaptcha challenge']"):
            print("❌ Challenge iframe not found")
            hcaptcha_solving = False
            return False
        
        # Switch to challenge iframe with longer timeout
        sb.switch_to_frame("iframe[title='Main content of the hCaptcha challenge']", timeout=30)
        time.sleep(3)
        
        # Wait for challenge images to load
        print("⏳ Waiting for challenge images to load...")
        max_wait = 10
        wait_time = 0
        
        while wait_time < max_wait:
            try:
                # Check if images are loaded by looking for actual image elements
                images_loaded = sb.execute_script("""
                    // Look for images in the challenge grid
                    const challengeContainer = document.querySelector('.challenge-container') || document.querySelector('.challenge') || document.body;
                    const images = challengeContainer.querySelectorAll('img');
                    
                    // Filter for actual challenge images (not placeholders)
                    const challengeImages = Array.from(images).filter(img => {
                        // Must have a real src (not data:image or empty)
                        if (!img.src || img.src.includes('data:image') || img.src === '') return false;
                        
                        // Must have proper dimensions
                        if (img.offsetWidth < 50 || img.offsetHeight < 50) return false;
                        
                        // Must be complete
                        if (!img.complete) return false;
                        
                        // Must be visible
                        const style = window.getComputedStyle(img);
                        if (style.display === 'none' || style.visibility === 'hidden') return false;
                        
                        return true;
                    });
                    
                    console.log('Found', challengeImages.length, 'challenge images');
                    return challengeImages.length >= 6; // Should have at least 6 images
                """)
                
                if images_loaded:
                    print("✅ Challenge images loaded!")
                    break
                else:
                    print(f"⏳ Images still loading... ({wait_time + 1}/{max_wait}s)")
                    time.sleep(2)  # Wait longer between checks
                    wait_time += 2
            except Exception as e:
                print(f"⏳ Waiting for images... ({wait_time + 1}/{max_wait}s) - Error: {e}")
                time.sleep(2)
                wait_time += 2
        
        if wait_time >= max_wait:
            print("⚠️ Images took too long to load, capturing anyway...")
        
        # Capture screenshot
        print("📸 Capturing screenshot...")
        sb.switch_to_default_content()
        screenshot = sb.driver.get_screenshot_as_png()
        
        with open("hcaptcha_challenge.png", "wb") as f:
            f.write(screenshot)
        print("💾 Screenshot saved")
        
        # Convert to base64
        screenshot_base64 = base64.b64encode(screenshot).decode('utf-8')
        
        # Send to 2captcha
        print("🧠 Sending to 2captcha...")
        task_id = create_2captcha_task(screenshot_base64)
        
        if not task_id:
            print("❌ Failed to create 2captcha task")
            hcaptcha_solving = False
            return False
        
        # Wait for result
        print("⏳ Waiting for 2captcha solution...")
        coordinates = get_2captcha_result(task_id)
        
        if not coordinates:
            print("❌ Failed to get 2captcha result")
            hcaptcha_solving = False
            return False
        
        print(f"🎯 Found {len(coordinates)} items to click")
        
        # Click on coordinates using CDP
        click_coordinates(sb, coordinates)
        
        # Click submit button (Skip/Next/Verify)
        click_submit_button(sb)
        
        # Wait and check for second challenge
        time.sleep(3)
        if sb.is_element_present("iframe[title='Main content of the hCaptcha challenge']"):
            print("🔍 Second hCaptcha challenge detected!")
            # Solve second challenge
            solve_hcaptcha_with_2captcha(sb)
        
        hcaptcha_solving = False
        return True
        
    except Exception as e:
        print(f"❌ Error solving hCaptcha: {e}")
        hcaptcha_solving = False
        return False

def create_2captcha_task(image_base64):
    """Create a 2captcha task for coordinate solving"""
    try:
        payload = {
            "clientKey": TWOCAPTCHA_API_KEY,
            "task": {
                "type": "CoordinatesTask",
                "body": image_base64,
                "comment": "Click on all items that match the instruction shown in the hCaptcha challenge. Look for the white modal popup and click on all correct items in the 3x3 grid.",
                "minClicks": 1,
                "maxClicks": 9
            }
        }
        
        response = requests.post(TWOCAPTCHA_CREATE_TASK_URL, json=payload)
        result = response.json()
        
        if result.get("errorId") == 0:
            task_id = result.get("taskId")
            print(f"✅ 2captcha task created: {task_id}")
            return task_id
        else:
            print(f"❌ 2captcha error: {result.get('errorDescription', 'Unknown error')}")
            return None
            
    except Exception as e:
        print(f"❌ Error creating 2captcha task: {e}")
        return None

def get_2captcha_result(task_id):
    """Get the result from 2captcha"""
    try:
        max_attempts = 30  # 5 minutes max
        attempt = 0
        
        while attempt < max_attempts:
            payload = {
                "clientKey": TWOCAPTCHA_API_KEY,
                "taskId": task_id
            }
            
            response = requests.post(TWOCAPTCHA_GET_RESULT_URL, json=payload)
            result = response.json()
            print(result)
            
            if result.get("errorId") == 0:
                status = result.get("status")
                
                if status == "ready":
                    solution = result.get("solution", {})
                    coordinates = solution.get("coordinates", [])
                    print(f"✅ 2captcha solved! Cost: {result.get('cost', 'N/A')}")
                    return coordinates
                elif status == "processing":
                    print(f"⏳ 2captcha processing... ({attempt + 1}/{max_attempts})")
                    time.sleep(10)
                    attempt += 1
                else:
                    print(f"⚠️ 2captcha status: {status}")
                    time.sleep(10)
                    attempt += 1
            else:
                print(f"❌ 2captcha error: {result.get('errorDescription', 'Unknown error')}")
                return None
        
        print("❌ 2captcha timeout")
        return None

    except Exception as e:
        print(f"❌ Error getting 2captcha result: {e}")
        return None

def click_coordinates(sb, coordinates):
    """Click on the provided coordinates using CDP mouse events (like test)"""
    print("🔄 Clicking on coordinates with CDP...")
    sb.switch_to_default_content()
    time.sleep(1)
    
    # Click each coordinate using CDP mouse events (same as test)
    for coord in coordinates:
        x = coord['x']
        y = coord['y']
        reason = coord.get('reason', 'No reason provided')
        
        print(f"🖱️ CDP clicking at full-screen coordinates ({x}, {y}) - {reason}")
        
        try:
            # Use CDP to send real mouse events (same as test)
            sb.execute_cdp_cmd("Input.dispatchMouseEvent", {
                "type": "mousePressed",
                "x": x,
                "y": y,
                "button": "left",
                "clickCount": 1
            })
            time.sleep(0.15)  # Short hold like test
            sb.execute_cdp_cmd("Input.dispatchMouseEvent", {
                "type": "mouseReleased",
                "x": x,
                "y": y,
                "button": "left",
                "clickCount": 1
            })
            print(f"✅ CDP click successful at ({x}, {y})")
            time.sleep(0.5)  # Wait to see if tile changes
            
        except Exception as e:
            print(f"❌ CDP click failed: {e}")
        
        time.sleep(0.5)

def click_submit_button(sb):
    """Click the submit button (Skip/Next/Verify) using dynamic coordinates"""
    print("🔍 Looking for submit button...")
    
    try:
        # Get browser window size dynamically
        window_size = sb.driver.get_window_size()
        window_width = window_size['width']
        window_height = window_size['height']
        
        # Get hCaptcha modal position dynamically
        modal_element = sb.find_element("iframe[title='Main content of the hCaptcha challenge']")
        modal_rect = modal_element.rect
        
        # Calculate button position relative to modal
        # Button is at bottom-right of modal
        button_x = modal_rect['x'] + modal_rect['width'] - 35  # Right side minus margin
        button_y = modal_rect['y'] + modal_rect['height'] - 20  # Bottom minus margin
        
        print(f"🖱️ CDP clicking submit button at ({button_x}, {button_y})")
        print(f"📏 Modal: x={modal_rect['x']}, y={modal_rect['y']}, w={modal_rect['width']}, h={modal_rect['height']}")
        
        # Use CDP to click the button
        sb.execute_cdp_cmd("Input.dispatchMouseEvent", {
            "type": "mousePressed",
            "x": button_x,
            "y": button_y,
            "button": "left",
            "clickCount": 1
        })
        time.sleep(0.15)
        sb.execute_cdp_cmd("Input.dispatchMouseEvent", {
            "type": "mouseReleased",
            "x": button_x,
            "y": button_y,
            "button": "left",
            "clickCount": 1
        })
        print(f"✅ Submit button clicked at ({button_x}, {button_y})")
        return True
        
    except Exception as e:
        print(f"⚠️ Error clicking submit button: {e}")
        return False

def handle_hcaptcha(sb, context="main"):
    """Handle hCaptcha detection and solving"""
    global hcaptcha_checkbox_clicked
    
    hcaptcha_selectors = [
        "iframe[data-hcaptcha-widget-id]",
        "iframe[src*='hcaptcha.com']",
        "iframe[title*='hCaptcha']",
        ".h-captcha iframe"
    ]
    
    for selector in hcaptcha_selectors:
        if sb.is_element_present(selector):
            print(f"🔍 hCaptcha detected in {context} with selector: {selector}")
            
            if hcaptcha_checkbox_clicked:
                print("⚠️ hCaptcha checkbox already clicked, skipping...")
                return True
            
            print("🖱️ Clicking hCaptcha checkbox...")
            
            try:
                sb.click(selector)
                print("✅ hCaptcha checkbox clicked")
                hcaptcha_checkbox_clicked = True
                time.sleep(2)
                
                # Wait for challenge
                print("⏳ Waiting for hCaptcha challenge...")
                max_wait = 10
                wait_time = 0
                
                while wait_time < max_wait:
                    if sb.is_element_present("iframe[src*='hcaptcha.com'][title*='challenge']"):
                        print("🔍 hCaptcha challenge detected!")
                        if not hcaptcha_solving:
                            solve_hcaptcha_with_2captcha(sb)
                        break
                    time.sleep(1)
                    wait_time += 1
                
                if wait_time >= max_wait:
                    print("✅ hCaptcha appears to be solved without challenge!")
                
                return True
                
            except Exception as e:
                print(f"⚠️ Could not click hCaptcha: {e}")
                return False
    
    return False

def fill_form(sb):
    """Fill the Vanilla Gift form"""
    print("📝 Filling form...")
    
    # Wait for form
    sb.wait_for_element_present("#cardnumber", timeout=300)
    print("📝 Form loaded")

    # Fill card number
    sb.type("#cardnumber", CARD_NUMBER)
    print("✅ Card number entered")

    # Parse expiry date
    if "/" in EXPIRY_DATE:
        mm, yy = EXPIRY_DATE.split("/", 1)
        mm = mm.strip()
        yy = yy.strip()[-2:]
    else:
        mm, yy = "", ""

    # Fill expiry month and year
    sb.type("#expMonth", mm)
    sb.type("#expirationYear", yy)
    print("✅ Expiry date entered")

    # Fill security code
    sb.type("#cvv", SECURITY_CODE)
    print("✅ Security code entered")

    # Click continue
    time.sleep(3)
    sb.click("#brandLoginForm_button")
    print("✅ Clicked Continue")

def main():
    """Main function"""
    with SB(
        uc=True,
        locale="en",
        proxy=PROXY,
    ) as sb:
        
        print("🚀 Starting Vanilla Gift automation...")
        
        # Navigate and handle initial captcha
        sb.activate_cdp_mode(VANILLA_URL)
        print("🌐 Navigated to Vanilla Gift website")
        sb.sleep(2.2)
        sb.uc_gui_click_captcha()
        
        # Wait for Incapsula
        sb.wait_for_element_present("#main-iframe", timeout=20)
        print("📝 Incapsula loaded")
        time.sleep(5)
        
        # Handle Incapsula iframe
        if sb.is_element_present("#main-iframe"):
            print("🛡️ Incapsula protection detected!")
            
            max_wait = 30
            wait_time = 0
            
            while sb.is_element_present("#main-iframe") and wait_time < max_wait:
                time.sleep(1)
                wait_time += 1
                print(f"⏳ Waiting for Incapsula... ({wait_time}/{max_wait}s)")
                
                try:
                    sb.switch_to_frame("#main-iframe")
                    if handle_hcaptcha(sb, "Incapsula iframe"):
                        sb.switch_to_default_content()
                        break
                    sb.switch_to_default_content()
                except Exception as e:
                    print(f"⚠️ Error handling Incapsula iframe: {e}")
                    sb.switch_to_default_content()
            
            if wait_time >= max_wait:
                print("⚠️ Incapsula protection took too long, continuing...")
        else:
                print("✅ Incapsula protection completed!")
        
        # Handle main page hCaptcha
        handle_hcaptcha(sb, "main page")
        
        # Fill form
        fill_form(sb)
        
        # Check for additional hCaptcha after form submission
        time.sleep(30000)
        if sb.is_element_present(".h-captcha iframe"):
            print("🔍 Additional hCaptcha detected after form submission!")
            handle_hcaptcha(sb, "after form submission")

    # Wait for results
    print("⏳ Waiting for results...")
    time.sleep(5)
    
    if "balance" in sb.get_page_source().lower():
        print("✅ Balance information found!")
    else:
        print("⚠️ Check results manually")

    # Keep browser open
    print("🕒 Keeping browser open for inspection...")
    time.sleep(3000000)

if __name__ == "__main__":
    main()