"""
SmartReply MVP - AI Reply Generator (Production Ready)
Press Ctrl+Shift+G to generate replies from copied text
Complete with API debugging and error handling
"""

import os
import sys
import re
import time
import threading

# CRITICAL: Suppress Qt warnings BEFORE any Qt imports
os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '0'
os.environ['QT_SCALE_FACTOR'] = '1'
os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '0'

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pynput import keyboard
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QPushButton, QLabel
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QCursor
import pyperclip
import pyautogui

# Load API key
load_dotenv()
API_KEY = os.getenv('GEMINI_API_KEY')

if not API_KEY:
    print("=" * 60)
    print("ERROR: No API key found!")
    print("=" * 60)
    print("\nPlease create a .env file with:")
    print("GEMINI_API_KEY=your-api-key-here")
    print("\nGet your API key from: https://ai.google.dev")
    print("=" * 60)
    sys.exit(1)


class GeminiClient:
    """Gemini API client with complete error handling and debugging"""
    
    def __init__(self, api_key: str):
        self.client = genai.Client(api_key=api_key)
        self.model = "gemini-2.0-flash-exp"  # Using 2.0 flash for reliability
        print(f"✅ Gemini client initialized with model: {self.model}")
        
        # Test API connection on startup
        self.test_api()
    
    def test_api(self):
        """Test if API key and model work"""
        try:
            print("🧪 Testing API connection...")
            response = self.client.models.generate_content(
                model=self.model,
                contents="Say hello in one word",
                config=types.GenerateContentConfig(max_output_tokens=10)
            )
            
            if hasattr(response, 'text') and response.text:
                print(f"✅ API test successful: '{response.text.strip()}'")
                return True
            else:
                print(f"❌ API test failed: No text in response")
                print(f"   Response object: {response}")
                return False
        except Exception as e:
            print(f"❌ API test error: {e}")
            return False
    
    def generate_replies(self, context: str) -> dict:
        """Generate 4 reply options from context"""
        
        prompt = f"""Based on this conversation context, generate 4 different reply options.

Conversation:
{context}

Generate replies in EXACTLY this format:
FORMAL: [write a professional and polite reply here]

CASUAL: [write a friendly and conversational reply here]

BRIEF: [write a short and concise reply here]

DETAILED: [write a comprehensive and thorough reply here]"""
        
        try:
            print("📡 Calling Gemini API...")
            
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7,
                    max_output_tokens=1000,
                    top_p=0.95
                )
            )
            
            # Debug response object
            print(f"📦 Response type: {type(response).__name__}")
            
            # Try to extract text
            response_text = None
            
            # Method 1: Direct .text attribute
            if hasattr(response, 'text'):
                try:
                    response_text = response.text
                    if response_text:
                        print(f"✅ Got {len(response_text)} chars via .text")
                except Exception as e:
                    print(f"⚠️  .text failed: {e}")
            
            # Method 2: Via candidates
            if not response_text and hasattr(response, 'candidates'):
                try:
                    if response.candidates and len(response.candidates) > 0:
                        candidate = response.candidates[0]
                        if hasattr(candidate, 'content'):
                            content = candidate.content
                            if hasattr(content, 'parts') and content.parts:
                                part = content.parts[0]
                                if hasattr(part, 'text'):
                                    response_text = part.text
                                    print(f"✅ Got {len(response_text)} chars via candidates")
                except Exception as e:
                    print(f"⚠️  candidates failed: {e}")
            
            # Validate
            if not response_text or len(response_text) < 20:
                print(f"❌ Empty or invalid response")
                print(f"   Content: '{response_text}'")
                return self._fallback_replies()
            
            print(f"📝 Response preview: {response_text[:120]}...")
            
            # Parse replies
            parsed = self._parse_replies(response_text)
            
            # Verify parsing worked
            success_count = sum(1 for v in parsed.values() if v and not v.startswith("Thank you for"))
            print(f"✅ Parsed {success_count}/4 unique replies")
            
            return parsed
        
        except Exception as e:
            print(f"❌ API Error: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return self._fallback_replies()
    
    def _parse_replies(self, text: str) -> dict:
        """Extract replies using regex patterns"""
        
        if not text or not isinstance(text, str):
            return self._fallback_replies()
        
        replies = {}
        patterns = {
            'formal': r'FORMAL:\s*(.+?)(?=\n\n|CASUAL:|BRIEF:|DETAILED:|$)',
            'casual': r'CASUAL:\s*(.+?)(?=\n\n|BRIEF:|DETAILED:|FORMAL:|$)',
            'brief': r'BRIEF:\s*(.+?)(?=\n\n|DETAILED:|FORMAL:|CASUAL:|$)',
            'detailed': r'DETAILED:\s*(.+?)(?=\n\n|FORMAL:|CASUAL:|BRIEF:|$)'
        }
        
        # Try to extract each type
        for key, pattern in patterns.items():
            try:
                match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
                if match:
                    extracted = match.group(1).strip()
                    # Remove any trailing labels
                    extracted = re.sub(r'\n\s*(FORMAL|CASUAL|BRIEF|DETAILED):\s*$', '', extracted, flags=re.IGNORECASE)
                    replies[key] = extracted
                else:
                    replies[key] = None
            except Exception as e:
                print(f"⚠️  Parse error for {key}: {e}")
                replies[key] = None
        
        # Fill missing with fallback
        fallback = self._fallback_replies()
        for key in replies:
            if not replies[key]:
                replies[key] = fallback[key]
        
        return replies
    
    def _fallback_replies(self) -> dict:
        """Fallback replies when API fails"""
        return {
            'formal': "Thank you for your message. I will respond shortly.",
            'casual': "Thanks! I'll get back to you soon.",
            'brief': "Thanks! Will reply soon.",
            'detailed': "Thank you for reaching out. I appreciate your message and will provide a detailed response as soon as possible."
        }


class WorkerSignals(QObject):
    """Signals for thread-safe communication"""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class OverlayWindow(QWidget):
    """Overlay window for displaying reply options"""
    
    def __init__(self, gemini_client):
        super().__init__()
        self.gemini = gemini_client
        self.replies = None
        self.signals = WorkerSignals()
        
        # Connect signals
        self.signals.finished.connect(self._on_replies_ready)
        self.signals.error.connect(self._on_error)
        
        self._setup_ui()
        self._setup_timers()
    
    def _setup_ui(self):
        """Initialize the user interface"""
        # Window configuration
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setFixedWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        
        # Main layout
        layout = QVBoxLayout()
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        # Title
        self.title = QLabel("✨ SmartReply")
        self.title.setStyleSheet("""
            font-size: 16px; 
            font-weight: bold; 
            padding: 10px;
            color: #1976D2;
        """)
        layout.addWidget(self.title)
        
        # Status
        self.status = QLabel("🔄 Generating replies...")
        self.status.setStyleSheet("font-size: 12px; padding: 5px; color: #666;")
        layout.addWidget(self.status)
        
        # Button style
        btn_style = """
            QPushButton {
                background: #2196F3;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 14px;
                font-size: 13px;
                text-align: left;
                font-weight: 500;
            }
            QPushButton:hover {
                background: #1976D2;
            }
            QPushButton:pressed {
                background: #0D47A1;
            }
        """
        
        # Buttons
        self.btn_formal = QPushButton("📝 Formal")
        self.btn_formal.setStyleSheet(btn_style)
        self.btn_formal.clicked.connect(lambda: self.select_reply('formal'))
        self.btn_formal.hide()
        layout.addWidget(self.btn_formal)
        
        self.btn_casual = QPushButton("💬 Casual")
        self.btn_casual.setStyleSheet(btn_style)
        self.btn_casual.clicked.connect(lambda: self.select_reply('casual'))
        self.btn_casual.hide()
        layout.addWidget(self.btn_casual)
        
        self.btn_brief = QPushButton("⚡ Brief")
        self.btn_brief.setStyleSheet(btn_style)
        self.btn_brief.clicked.connect(lambda: self.select_reply('brief'))
        self.btn_brief.hide()
        layout.addWidget(self.btn_brief)
        
        self.btn_detailed = QPushButton("📄 Detailed")
        self.btn_detailed.setStyleSheet(btn_style)
        self.btn_detailed.clicked.connect(lambda: self.select_reply('detailed'))
        self.btn_detailed.hide()
        layout.addWidget(self.btn_detailed)
        
        # Hint
        self.hint = QLabel("Press ESC to close • 1-4 for quick select")
        self.hint.setStyleSheet("font-size: 9px; color: #999; padding: 5px;")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.hide()
        layout.addWidget(self.hint)
        
        self.setLayout(layout)
        self.setStyleSheet("background: white; border: 1px solid #ddd; border-radius: 10px;")
    
    def _setup_timers(self):
        """Create timers in main thread"""
        self.auto_close_timer = QTimer(self)
        self.auto_close_timer.setSingleShot(True)
        self.auto_close_timer.timeout.connect(self.hide)
        
        self.action_timer = QTimer(self)
        self.action_timer.setSingleShot(True)
    
    def generate(self, context: str):
        """Start reply generation"""
        # Position near cursor
        cursor_pos = QCursor.pos()
        x = cursor_pos.x() + 20
        y = cursor_pos.y() + 20
        
        # Screen bounds
        screen = QApplication.primaryScreen().geometry()
        if x + self.width() > screen.right():
            x = screen.right() - self.width() - 20
        if y + self.height() > screen.bottom():
            y = cursor_pos.y() - self.height() - 20
        
        self.move(x, y)
        
        # Show loading
        self.title.setText("✨ SmartReply")
        self.status.show()
        self.btn_formal.hide()
        self.btn_casual.hide()
        self.btn_brief.hide()
        self.btn_detailed.hide()
        self.hint.hide()
        self.show()
        
        # Start worker
        worker = threading.Thread(
            target=self._worker_generate,
            args=(context,),
            daemon=True
        )
        worker.start()
    
    def _worker_generate(self, context: str):
        """Worker thread - generate replies"""
        try:
            replies = self.gemini.generate_replies(context)
            self.signals.finished.emit(replies)
        except Exception as e:
            self.signals.error.emit(str(e))
    
    def _on_replies_ready(self, replies: dict):
        """Handle replies ready"""
        self.replies = replies
        
        # Hide loading
        self.status.hide()
        
        # Set tooltips and show buttons
        for btn, key in [
            (self.btn_formal, 'formal'),
            (self.btn_casual, 'casual'),
            (self.btn_brief, 'brief'),
            (self.btn_detailed, 'detailed')
        ]:
            text = replies[key]
            tooltip = text[:150] + "..." if len(text) > 150 else text
            btn.setToolTip(tooltip)
            btn.show()
        
        self.hint.show()
        self.auto_close_timer.start(30000)
        
        print("✅ Replies ready! Click a button or press 1-4.\n")
    
    def _on_error(self, error_msg: str):
        """Handle error"""
        self.title.setText("❌ Error")
        self.status.setText(error_msg[:60])
        self.auto_close_timer.start(3000)
    
    def select_reply(self, reply_type: str):
        """Handle reply selection"""
        if not self.replies or reply_type not in self.replies:
            return
        
        text = self.replies[reply_type]
        
        # Copy
        pyperclip.copy(text)
        print(f"✅ Copied {reply_type} reply!")
        print(f"📋 {text}\n")
        
        # Confirm
        self.title.setText("✓ Copied!")
        
        # Hide
        self.action_timer.timeout.connect(self.hide)
        self.action_timer.start(600)
        
        # Auto-paste
        def paste():
            time.sleep(0.3)
            pyautogui.hotkey('ctrl', 'v')
        
        threading.Thread(target=paste, daemon=True).start()
    
    def keyPressEvent(self, event):
        """Keyboard shortcuts"""
        key = event.key()
        
        if key == Qt.Key.Key_Escape:
            self.hide()
        elif key >= Qt.Key.Key_1 and key <= Qt.Key.Key_4:
            types = ['formal', 'casual', 'brief', 'detailed']
            idx = key - Qt.Key.Key_1
            if self.replies and idx < len(types):
                self.select_reply(types[idx])
        else:
            super().keyPressEvent(event)
    
    def hideEvent(self, event):
        """Cleanup"""
        self.auto_close_timer.stop()
        self.action_timer.stop()
        super().hideEvent(event)


class HotkeySignal(QObject):
    """Signal for thread-safe hotkey communication"""
    triggered = pyqtSignal(str)


class SmartReplyMVP:
    """Main application controller"""
    
    def __init__(self):
        # Qt app
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName("SmartReply")
        
        # Gemini client
        print("\n🔄 Initializing Gemini API client...")
        self.gemini = GeminiClient(API_KEY)
        
        # Overlay
        self.overlay = OverlayWindow(self.gemini)
        
        # Hotkey signal
        self.hotkey_signal = HotkeySignal()
        self.hotkey_signal.triggered.connect(self._handle_context)
        
        # Hotkey listener
        self.listener = keyboard.GlobalHotKeys({
            '<ctrl>+<shift>+g': self._on_hotkey
        })
        self.listener.start()
        
        # Startup message
        self._print_startup()
    
    def _print_startup(self):
        """Print startup info"""
        print("\n" + "=" * 60)
        print("✅ SmartReply MVP Started!")
        print("=" * 60)
        print("\n📌 How to use:")
        print("   1. SELECT text (highlight it)")
        print("   2. Press Ctrl+C to copy")
        print("   3. Press Ctrl+Shift+G to generate replies")
        print("   4. Click a button or press 1-4")
        print("\n⌨️  Shortcuts:")
        print("   • Ctrl+Shift+G  →  Generate replies")
        print("   • 1, 2, 3, 4    →  Select reply")
        print("   • ESC           →  Close")
        print("   • Ctrl+C        →  Exit app")
        print("\n🔑 Model: Gemini 2.0 Flash")
        print("💡 Tip: Test in Notepad first!")
        print("=" * 60 + "\n")
    
    def _on_hotkey(self):
        """Hotkey callback"""
        try:
            print("⏳ Hotkey detected...")
            
            # Get clipboard
            context = ""
            try:
                context = pyperclip.paste()
            except Exception as e:
                print(f"❌ Clipboard error: {e}\n")
                return
            
            # Validate
            if not context or len(context.strip()) < 10:
                print("⚠️  Clipboard empty or too short")
                print(f"   Length: {len(context)} chars")
                print("\n💡 Steps:")
                print("   1. SELECT text")
                print("   2. Press Ctrl+C")
                print("   3. Press Ctrl+Shift+G\n")
                return
            
            context = context.strip()
            
            print(f"✅ Found {len(context)} chars")
            print(f"📝 Preview: {context[:100]}...")
            
            # Emit to main thread
            self.hotkey_signal.triggered.emit(context)
        
        except Exception as e:
            print(f"❌ Error: {e}\n")
    
    def _handle_context(self, context: str):
        """Handle in main thread"""
        if len(context) > 2000:
            context = context[-2000:]
            print("   (Limited to 2000 chars)")
        
        print("🚀 Generating...\n")
        self.overlay.generate(context)
    
    def run(self):
        """Run app"""
        try:
            return self.app.exec()
        except KeyboardInterrupt:
            return 0


def main():
    """Entry point"""
    try:
        app = SmartReplyMVP()
        sys.exit(app.run())
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Fatal: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
