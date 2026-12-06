import game_framework
import packet
from character import Character
import game_world
import intro_mode
from map import PalaceMap, Timer, HpBar, WinCount
from ai_controller import AIController
from character_frame import *
from interaction import HitBoxManager
import time
from round_sync import *
from remote_controller import RemoteController
import os
from sdl2 import sdlttf
import sdl2
from ctypes import c_int, byref
from chat_manager import Chat_Manager

small_font = None
font = None
big_font = None
TICK_INTERVAL = 0.05# 1/frame
tick_timer = 0.0

pressed_keys = set()# 현재 누르고 있는 키
pending_packets = []

running = True
debug_hitbox = False
round_over = False

ROUND_OVER_DELAY = 3.0
round_over_timer = 0.0
round_reset_timer = 0.0

def reset_round():
    global round_over, round_reset_timer
    round_over = False

    common.c1, common.c2 = common.characters
    if common.game_mode != 'Network':
        if common.c1.hp <= 0 :
            common.c2.win_count += 1
        elif common.c2.hp <= 0 :
            common.c1.win_count += 1

    common.game_timer.total_time = 0.0
    common.c1.reset(100,120)
    common.c2.reset(700,120)
    common.c1.xPos = common.palace_map.w / 2 - 200
    common.c2.xPos = common.palace_map.w / 2 + 300
    common.palace_map.window_left = int(common.palace_map.w / 2 - common.palace_map.cw / 2)
    if common.c1.win_count >= 2 or common.c2.win_count >= 2:
        game_framework.change_mode(intro_mode)

def handle_events():
    global running, pressed_keys
    if common.game_mode == 'Network' and net_state.chat_manager.chat_active:
        event = sdl2.SDL_Event()

        while sdl2.SDL_PollEvent(byref(event)):
            if event.type == sdl2.SDL_QUIT:
                game_framework.quit()
            else:
                net_state.chat_manager.handle_chat_event(event)
        return


    event_list = get_events()
    global debug_hitbox

    for event in event_list:
                if common.game_mode == 'Network':
                    if event.type == SDL_QUIT:
                        game_framework.quit()
                    elif event.type == SDL_KEYDOWN: # 게임 플레이중
                        if event.key == SDLK_F1: #히트박스 그리기
                            debug_hitbox = not debug_hitbox
                        elif event.key == SDLK_F5:
                            net_state.PERFOMANCE_RATE = not net_state.PERFOMANCE_RATE
                        elif event.key == SDLK_RETURN:
                            net_state.chat_manager.start_chat()
                        else:
                            pressed_keys.add(event.key)
                            my_character = common.characters[net_state.my_player_num]
                            my_character.handle_event(event)
                    elif event.type == SDL_KEYUP:
                        pressed_keys.discard(event.key)
                        # 내 캐릭터 조종
                        my_character = common.characters[net_state.my_player_num]
                        my_character.handle_event(event)

                else:
                    if event.type == SDL_QUIT:
                        game_framework.quit()
                    elif event.type == SDL_KEYDOWN:
                        if event.key == SDLK_ESCAPE:
                            running = False
                        elif  event.key == SDLK_r:
                            game_framework.change_mode(intro_mode)
                        elif event.key == SDLK_F1: #히트박스 그리기
                            debug_hitbox = not debug_hitbox
                        elif event.key == SDLK_F2: #플레이어 공격력 최대치로 조절
                            common.c1.atk = 100
                            common.c2.atk = 100
                            pass
                        elif event.key == SDLK_F4: #타이머 종료
                            common.game_timer.total_time = 117.0
                        else:
                            for c in common.characters:
                                c.handle_event(event)
                    elif event.type == SDL_KEYUP:
                        # 싱글 및 로컬 2인 플레이
                        for c in common.characters:
                            c.handle_event(event)

# 초기 설정
def init():
    global small_font, font, big_font
    if common.game_mode == "Network":
        begin_match()

    font_path = os.path.join(os.path.dirname(__file__), 'ENCR10B.TTF')
    if small_font is None:
        small_font = load_font(font_path, 15)
    if font is None:
        font = load_font(font_path, 30)
    if big_font is None:
        big_font = load_font(font_path, 50)

    common.palace_map = PalaceMap()
    common.game_timer = Timer()
    common.hitbox_manager = HitBoxManager()
    common.round_over = False
    common.round_over_timer = 0.0
    common.match_over = False

    game_world.add_object(common.palace_map)
    game_world.add_object(common.game_timer, 1)
    # p1의 캐릭터 생성
    if common.game_mode == 'Single Player':
        if common.p1_character_num == 0:
            common.c1 = Character(ShingoFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 1:
            common.c1 = Character(KimFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 2:
            common.c1 = Character(YuriFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        if common.stage_num == 0:
            common.c2 = Character(KimFrameInfo(), keymap=common.KEYMAP_P2, x=700, y=120)
            common.ai_player = AIController(common.c2, common.c1)

    # p2의 캐릭터 생성/멀티용 캐릭터 생성
    if common.game_mode == 'Two Player':
        if common.p1_character_num == 0:
            common.c1 = Character(ShingoFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 1:
            common.c1 = Character(KimFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 2:
            common.c1 = Character(YuriFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        if common.p2_character_num == 0:
            common.c2 = Character(ShingoFrameInfo(), keymap=common.KEYMAP_P2, x=700, y=120)
        elif common.p2_character_num == 1:
            common.c2 = Character(KimFrameInfo(), keymap=common.KEYMAP_P2, x=700, y=120)
        elif common.p2_character_num == 2:
            common.c2 = Character(YuriFrameInfo(), keymap=common.KEYMAP_P2, x=700, y=120)

    if common.game_mode == 'Network':
        if common.p1_character_num == 0:
            common.c1 = Character(ShingoFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 1:
            common.c1 = Character(KimFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        elif common.p1_character_num == 2:
            common.c1 = Character(YuriFrameInfo(), keymap=common.KEYMAP_P1, x=100, y=120)
        if common.p2_character_num == 0:
            common.c2 = Character(ShingoFrameInfo(), keymap=common.KEYMAP_P1, x=700, y=120)
        elif common.p2_character_num == 1:
            common.c2 = Character(KimFrameInfo(), keymap=common.KEYMAP_P1, x=700, y=120)
        elif common.p2_character_num == 2:
            common.c2 = Character(YuriFrameInfo(), keymap=common.KEYMAP_P1, x=700, y=120)
        if net_state.my_player_num == 0:
            common.ai_player = RemoteController(common.c2)
        else:
            common.ai_player = RemoteController(common.c1)




    common.characters = [common.c1, common.c2]
    common.p1_HpBar = HpBar(common.c1, 175, 550)
    common.p2_HpBar = HpBar(common.c2, 625, 550)
    common.p1_win_counter = WinCount(common.c1, 280, 500)
    common.p2_win_counter = WinCount(common.c2, 487, 500)
    game_world.add_object(common.p1_HpBar, 1)
    game_world.add_object(common.p2_HpBar, 1)
    game_world.add_object(common.p1_win_counter, 1)
    game_world.add_object(common.p2_win_counter, 1)
    common.c1.xPos = common.palace_map.w/2 - 200
    common.c2.xPos = common.palace_map.w/2 + 300
    common.palace_map.window_left = int(common.palace_map.w/2 - common.palace_map.cw/2)
    if common.c1.xPos < common.c2.xPos:
        common.c1.face_dir = 1
        common.c2.face_dir = -1
    else:
        common.c1.face_dir = -1
        common.c2.face_dir = 1

    for c in common.characters:
        game_world.add_object(c)

    net_state.last_udp_recv_time = time.monotonic()
    net_state.Latency = False
    net_state.chat_manager = Chat_Manager()

    game_world.add_object(net_state.chat_manager)

def update():
    global round_over, round_over_timer,round_reset_timer

    # 네트워크 게임 데이터 수신
    if common.game_mode == 'Network':
        recv_tick_packet()
        if not net_state.is_connected:
            # 끊기면 인트로 모드로 전환
            game_framework.change_mode(intro_mode)

    # 기존 게임 업데이트
    game_world.update()


    common.c1, common.c2 = common.characters
    # 히트박스
    if common.hitbox_manager == None:
        common.hitbox_manager = HitBoxManager()

    if common.game_mode != 'Network':
        if common.game_mode == 'Single Player':
            common.ai_player.update()
            common.ai_player.run()
        if common.c1.hp <= 0 or common.c2.hp <= 0:
            if not round_over:
                round_over = True
                round_over_timer = ROUND_OVER_DELAY
            else:
                round_over_timer -= game_framework.frame_time
                if round_over_timer <= 0.0:
                    if common.c1.win_count >= 2 or common.c2.win_count >= 2:
                        game_framework.change_mode(intro_mode)
                    else:
                        reset_round()
        elif common.game_timer.total_time >= 60.0:
            if not round_over:
                round_over = True
                round_over_timer = ROUND_OVER_DELAY
            else:
                round_over_timer -= game_framework.frame_time
                if round_over_timer <= 0.0:
                    if common.c1.hp > common.c2.hp:
                        common.c1.win_count += 1
                    elif common.c2.hp > common.c1.hp:
                        common.c2.win_count += 1
                    if common.c1.win_count >= 2 or common.c2.win_count >= 2:
                        game_framework.change_mode(intro_mode)
                    else:
                        reset_round()

        if common.hitbox_manager:
            common.hitbox_manager.detect_body_overlaps()# 신체 겹침 해결
            common.hitbox_manager.detect_is_opponent_attacking()# 공격판정 확인
            common.hitbox_manager.update_face_dir(common.characters[0], common.characters[1])#  마주보게 하고
            common.hitbox_manager.detect_attack_hits()# 양측 피격판정
    elif common.game_mode == 'Network':
        # 서버에서 받은 네트워크 정보로 업데이트
        common.ai_player.update()

        if common.match_over:
            common.round_over_timer -= game_framework.frame_time
            if common.round_over_timer <= 0.0:
                game_framework.change_mode(intro_mode)

        if common.hitbox_manager:
            common.hitbox_manager.detect_body_overlaps()
            common.hitbox_manager.detect_is_opponent_attacking()
            common.hitbox_manager.update_face_dir(common.characters[0], common.characters[1])
            common.hitbox_manager.detect_online_hit(common.characters, net_state.my_player_num)# 내 공격판정




    # 네트워크 입력 전송
    if common.game_mode == 'Network':
        send_tick_packet()

def draw():
    clear_canvas()
    game_world.render()
    if debug_hitbox:
        common.hitbox_manager.debug_draw()

    if small_font is not None and font is not None and big_font is not None:
        text_width = c_int()
        text_height = c_int()

        if common.match_over and (common.c1.win_count >= 2 or common.c2.win_count >= 2):
            message = "Draw"
            if net_state.my_player_num == 0:
                if common.c1.win_count >= 2:
                    message = "You Win!"
                elif common.c2.win_count >= 2:
                    message = "You Lose"
            elif net_state.my_player_num == 1:
                if common.c2.win_count >= 2:
                    message = "You Win!"
                elif common.c1.win_count >= 2:
                    message = "You Lose"

            sdlttf.TTF_SizeUTF8(big_font.font, message.encode('utf-8'), byref(text_width), byref(text_height))
            width = (get_canvas_width() - text_width.value) // 2
            height = (get_canvas_width() - text_height.value) // 2

            sdlttf.TTF_SetFontOutline(big_font.font, 1)
            big_font.draw(width, height, message, (0, 0, 0))
            sdlttf.TTF_SetFontOutline(big_font.font, 0)
            big_font.draw(width, height, message, (0, 0, 255))
        elif common.round_over and common.stage_winner is not None:
            # 반투명 배경
            #draw_rectangle(0, 0, get_canvas_width(), get_canvas_height())
            # 라운드 종료 문구
            if common.stage_winner >= 2:
                message = "Draw"
            else:
                message = f"{common.stage_winner + 1}P WIN!"

            sdlttf.TTF_SizeUTF8(big_font.font, message.encode('utf-8'), byref(text_width), byref(text_height))
            width = (get_canvas_width() - text_width.value) // 2
            height = get_canvas_height() // 2
            sdlttf.TTF_SetFontOutline(big_font.font, 1)
            big_font.draw(width, height, message, (0, 0, 0))
            sdlttf.TTF_SetFontOutline(big_font.font, 0)
            big_font.draw(width, height, message, (0, 0, 255))

            message = f"ROUND OVER"
            sdlttf.TTF_SizeUTF8(font.font, message.encode('utf-8'), byref(text_width), byref(text_height))
            width = (get_canvas_width() - text_width.value) // 2
            height = get_canvas_height() // 2 - text_height.value
            sdlttf.TTF_SetFontOutline(font.font, 1)
            font.draw(width, height, message, (0, 0, 0))
            sdlttf.TTF_SetFontOutline(font.font, 0)
            font.draw(width, height, message, (255, 255, 0))


        if net_state.Latency:
            message = f"network delay"
            sdlttf.TTF_SizeUTF8(font.font, message.encode('utf-8'), byref(text_width), byref(text_height))
            width = (get_canvas_width() - text_width.value) // 2
            sdlttf.TTF_SetFontOutline(font.font, 1)
            font.draw(50, 300, message, (0, 0, 0))
            sdlttf.TTF_SetFontOutline(font.font, 0)
            font.draw(50, 300, message, (0, 0, 255))

        if net_state.PERFOMANCE_RATE:
            message1, message2 = net_state.debug_code
            sdlttf.TTF_SizeUTF8(small_font.font, message1.encode('utf-8'), byref(text_width), byref(text_height))
            height = get_canvas_height() - text_height.value
            sdlttf.TTF_SetFontOutline(small_font.font, 1)
            small_font.draw(0, height, message1, (255, 255, 255))
            sdlttf.TTF_SetFontOutline(small_font.font, 0)
            small_font.draw(0, height, message1, (0, 0, 0))

            sdlttf.TTF_SizeUTF8(small_font.font, message2.encode('utf-8'), byref(text_width), byref(text_height))
            width = get_canvas_width() - text_width.value
            sdlttf.TTF_SetFontOutline(small_font.font, 1)
            small_font.draw(width, height, message2, (255, 255, 255))
            sdlttf.TTF_SetFontOutline(small_font.font, 0)
            small_font.draw(width, height, message2, (0, 0, 0))


    update_canvas()


def finish():
    net_state.PERFOMANCE_RATE = False
    net_state.send_queue.put((packet.PKT_LEAVE, None))
    game_world.clear()


# ----------------------------------------------------------------
def get_key_mask():
    keys = 0x00
    if 1 - net_state.my_player_num:
        for key in pressed_keys:
            keys |= packet.KEY_TO_MASK_P1.get(key, 0)
    else:
        for key in pressed_keys:
            keys |= packet.KEY_TO_MASK_P2.get(key, 0)

    return keys

instant_tick_time = 0.016
ATTACK_KEY_MASK = {'lp': packet.KEY_LP, 'rp': packet.KEY_RP, 'rk': packet.KEY_RK, 'lk': packet.KEY_LK}
ATTACK_MASK_ALL = packet.KEY_LP | packet.KEY_RP | packet.KEY_RK | packet.KEY_LK
# 패킷 송신
def send_tick_packet():

    my_character = common.characters[net_state.my_player_num]
    keys = get_key_mask()
    # 네트워크로는 어떤 위치에서든 1P 컨트롤
    flag = 0
    for key in pressed_keys:
        mask = packet.KEY_TO_MASK_P1.get(key, 0)
        flag |= mask
    # 공격 중에는 키를 뗐어도 공격 종류를 계속 실어 보낸다
    attack_key = getattr(my_character.state_machine.cur_state, 'attack_key', None)
    if isinstance(attack_key, str) and attack_key in ATTACK_KEY_MASK:
        flag = (flag & ~ATTACK_MASK_ALL) | ATTACK_KEY_MASK[attack_key]

    seq = net_state.send_seq
    frame = max(0, min(255, int(my_character.frame)))
    body = packet.pack_tick_c2s(
        net_state.send_seq,
        net_state.my_player_num,
        keys,
        int(my_character.xPos),
        int(my_character.yPos),
        my_character.face_dir,
        my_character.get_state_id(),
        frame,
        flag
    )
    net_state.send_queue.put((packet.PKT_TICK_C2S,body))

    net_state.send_seq = (net_state.send_seq + 1) & 0xFFFF
# 패킷 수신
def recv_tick_packet():
    if not net_state.is_connected:
        return
    while True:
        packet_data = common.net_client_obj.pop_packet()

        if packet_data is None:
            break

        packet_type, body = packet_data

        if packet_type == packet.PKT_TICK_S2C and len(body) >= packet.TICK_S2C_SIZE:

            data = packet.unpack_tick_s2c(body)
            # 라운드 공통 정보
            apply_round_sync(data)

            # 상대 플레이어 정보
            if net_state.my_player_num == 0:
                remote_data = data["p2"]
            else:
                remote_data = data["p1"]
            common.ai_player.apply_tick(remote_data)

        elif packet_type == packet.PKT_HIT_RESULT and len(body) >= packet.HIT_RESULT_SIZE:
            data = packet.unpack_hit_result(body)
            common.ai_player.apply_hit(data)
            # 피격 결과 반영
        elif packet_type == packet.PKT_ROUND_END and len(body) >= packet.ROUND_END_SIZE:
            data = packet.unpack_round_end(body)
            common.stage_winner = data["winner"]
            # A가 구현한 경기 종료 반영 함수
            handle_round_end(data)
            #reset_round()
        elif packet_type == packet.PKT_ROUND_START and len(body) >= packet.ROUND_START_SIZE:
            data = packet.unpack_round_start(body)
            # 서버가 보낸 다음 라운드 시작 반영
            reset_round()
            handle_round_start(data)
        elif packet_type == packet.PKT_CHAT and len(body) >= packet.CHAT_SIZE:
            data = packet.unpack_chat(body)
            print(data)
            # 채팅창에 추가
            if data["player"] != net_state.my_player_num:
                net_state.chat_manager.recv_packet_message(data["message"])

    # 연결 끊김 확인
    elapsed = time.monotonic() - common.ai_player.lasttime
    # 연결이 끊겨 서버와 통신되지 않는 경우는 net_client의 수신 함수에서 처리됨
    # 일정 시간 이상 s2c 패킷이 오지 않은 경우 실행
    if elapsed >= net_state.UDP_TIMEOUT:
        if net_state.is_connected:
            print("UDP 수신 없음, 인트로 모드로 복귀")
            game_framework.change_mode(intro_mode)

    elif elapsed >= net_state.UDP_WARNING:
        if not net_state.Latency:
            print("UDP 수신 지연")
        net_state.Latency = True
    else:
        net_state.is_connected = True
        net_state.Latency = False