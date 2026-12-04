from sdl2 import sdlttf
from pico2d import *
from collections import deque
from ctypes import c_int, byref
import net_state
import packet
from PIL import Image

img = Image.new("RGBA", (240, 140), (128, 128, 128, 150))
img.save('GameMode_Image/Game_Play_Gray_Overlay.png')


class Chat_Manager:
    def __init__(self):
        self.chat_active = False
        self.chat_input = ""
        self.chat_messages = deque(maxlen=5)
        self.font = load_font(os.path.join(os.path.dirname(__file__), 'ENCR10B.TTF'), 15)
        self.text_width = c_int()
        self.text_height = c_int()
        self.overlay = load_image('GameMode_Image/Game_Play_Gray_Overlay.png')

    def update(self):
        pass
    def draw(self):
        if self.chat_active:
            message = self.chat_input
            self.overlay.draw(145, 450)
            sdlttf.TTF_SetFontOutline(self.font.font, 2)
            self.font.draw(25, 500, message, (0, 0, 0))
            sdlttf.TTF_SetFontOutline(self.font.font, 0)
            self.font.draw(25, 500, message, (255, 255, 255))
        for i, message in enumerate(self.chat_messages):
            sdlttf.TTF_SizeUTF8(self.font.font, message.encode('utf-8'), byref(self.text_width), byref(self.text_height))
            width = 25
            height = 480 - 20 * i
            sdlttf.TTF_SetFontOutline(self.font.font, 2)

            self.font.draw(width, height, message, (0, 0, 0))

            sdlttf.TTF_SetFontOutline(self.font.font, 0)

            self.font.draw(width, height, message, (255, 255, 255))


    def handle_chat_event(self, event):
        # 채팅중
        if event.type == SDL_TEXTINPUT:
            text = event.text.text.decode('utf-8')
            self.chat_input += text

        elif event.type == SDL_KEYDOWN:
            key = event.key.keysym.sym
            if key == SDLK_RETURN:
                if self.chat_input != "":
                    self.chat_messages.append(f"{net_state.my_player_num + 1}P: {self.chat_input}")  # 화면에 표시 후
                    self.send_packet_message()                  # 패킷에 담아 전달
                    self.chat_input = ""
                else:
                    self.chat_input = ""
                    self.stop_chat()
            elif event.key == SDLK_ESCAPE:
                self.chat_input = ""
                self.stop_chat()

        elif event.type == SDL_KEYUP:
            pass

    def start_chat(self):
        self.chat_active = True
        self.chat_input = ""
        SDL_StartTextInput()
    def stop_chat(self):
        self.chat_active = False
        SDL_StopTextInput()
    def send_packet_message(self):
        message = packet.pack_chat(net_state.my_player_num, self.chat_input)
        net_state.send_queue.put((packet.PKT_CHAT, message))

    def recv_packet_message(self, msg):
        self.chat_messages.append(f"{ 2 - net_state.my_player_num}P: {msg}")