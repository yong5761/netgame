import csv
from datetime import datetime
from pathlib import Path

RECORD_PATH = PATH(__file__).resolve().parent/"records.txt"

CHARACTER_NAMES={
    0: "신고",
    1: "김",
    2: "유리"
}

def save_match(my_player_num, my_character_num,
               opponent_character_num, win_count1, win_count2):
    if my_player_num not in (0, 1):
        return False

    if my_character_num not in CHARACTER_NAMES:
        return False

    if opponent_character_num not in CHARACTER_NAMES:
        return False

    if (win_count1, win_count2) not in (
            (2, 0), (2, 1), (0, 2), (1, 2)
    ):
        return False

    if my_player_num == 0:
        my_wins, opponent_wins = win_count1, win_count2
    else:
        my_wins, opponent_wins = win_count2, win_count1

    result = "승" if my_wins > opponent_wins else "패"

    row = [
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        f"{my_player_num + 1}P",
        CHARACTER_NAMES[my_character_num],
        CHARACTER_NAMES[opponent_character_num],
        result,
        f"{my_wins}:{opponent_wins}",
    ]

    try:
        with RECORD_PATH.open(
                "a", encoding="utf-8", newline=""
        ) as file:
            writer = csv.writer(
                file, delimiter="\t", lineterminator="\n"
            )
            writer.writerow(row)
    except OSError as error:
        print(f"[Record] 전적 저장 실패: {error}")
        return False

    return True

def load_totals():
    wins = 0
    losses = 0

    try:
        with RECORD_PATH.open(
                "r", encoding="utf-8", newline=""
        ) as file:
            reader = csv.reader(file, delimiter="\t")

            for row in reader:
                if len(row) != 6:
                    continue

                date_text, player, my_char, other_char, result, score = row

                try:
                    datetime.strptime(date_text, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue

                if player not in ("1P", "2P"):
                    continue

                if (my_char not in CHARACTER_NAMES.values()
                        or other_char not in CHARACTER_NAMES.values()):
                    continue

                if result == "승" and score in ("2:0", "2:1"):
                    wins += 1
                elif result == "패" and score in ("0:2", "1:2"):
                    losses += 1

    except FileNotFoundError:
        # 첫 실행: 아직 전적 파일이 없음
        return 0, 0
    except (OSError, UnicodeError, csv.Error) as error:
        print(f"[Record] 전적 읽기 실패: {error}")

    return wins, losses