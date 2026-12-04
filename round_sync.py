import record
import common
import packet
import net_state

match_record_saved = False

def begin_match():
    global match_record_saved
    match_record_saved = False


def apply_round_sync(data):
    # 플레이어 체력 동기화
    common.c1.hp = data["p1_hp"]
    common.c2.hp = data["p2_hp"]

    # 경기 시간 동기화
    common.game_timer.remaining_time = max(0, min(60, int(data["remaining_time"])))


def handle_round_end(data):
    global match_record_saved

    # 라운드 종료 상태
    common.round_over = True

    # 서버가 보낸 누적 승수를 캐릭터에 반영
    common.c1.win_count = data['win_count1']
    common.c2.win_count = data['win_count2']

    # 라운드 종료 후 처리
    common.round_over_timer = 3.0
    common.match_over = bool(data['match_over'])

    if common.game_mode != "Network":
        return

    if data["match_over"] != 1 or match_record_saved:
        return

    my_player_num = net_state.my_player_num
    if my_player_num not in (0, 1):
        return

    characters = (
        common.p1_character_num,
        common.p2_character_num,
    )

    saved = record.save_match(
        my_player_num,
        characters[my_player_num],
        characters[1 - my_player_num],
        data["win_count1"],
        data["win_count2"],
    )

    if saved:
        match_record_saved = True
    else:
        print("[Record] 이번 매치의 전적을 저장하지 못했습니다.")

def handle_round_start(data):
    common.c1, common.c2 = common.characters

    start_data = (
        (common.c1, data['start_x1'], data['hp1']),
        (common.c2, data['start_x2'], data['hp2'])
    )

    for character, start_x, hp in start_data:
        character.reset(start_x, 120)

        character.state_machine.cur_state.exit(('ROUND_START', None))

        character.is_attacking = False
        character.is_hitted = False
        character.is_guarding = False
        character.is_opponent_attacking = False
        character.is_succeeded_attack = False
        character.is_enable_combo = False
        character.combo_count = 0
        character.get_damage = True
        character.attack_hitbox.reset_rect()

        character.state_machine.cur_state = character.IDLE
        character.IDLE.enter(('ROUND_START', None))

        character.xPos = start_x
        character.yPos = 120
        character.vx = 0.0
        character.vy = 0.0
        character.hp = hp
        character.atk = 5

    if common.c1.xPos <= common.c2.xPos:
        common.c1.face_dir = 1
        common.c2.face_dir = -1
    else:
        common.c1.face_dir = -1
        common.c2.face_dir = 1

    if common.hitbox_manager is not None:
        common.hitbox_manager.hit_reported = False

    if common.ai_player is not None:
        common.ai_player.packet_data = None

    common.game_timer.total_time = 0.0
    common.game_timer.remaining_time = 60
    common.palace_map.window_left = int(
        common.palace_map.w / 2 - common.palace_map.cw / 2
    )

    common.round_over = False
    common.round_over_timer = 0.0
    common.match_over = False


# 4바이트 상태 보고 생성 함수
def build_hit_report(victim, attacker, dmg, guarding):
    return bytes((victim, attacker, dmg, int(guarding)))


def report_hit(victim, attacker, dmg, guarding):
    if not net_state.is_connected:
        return False

    if common.round_over or common.match_over:
        return False

    if net_state.my_player_num not in (0, 1):
        return False

    if victim != net_state.my_player_num:
        return False

    body = build_hit_report(victim, attacker, dmg, guarding)
    net_state.send_queue.put((packet.PKT_HIT_REPORT, body))
    return True