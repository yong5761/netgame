#include "session_manager.h"
#include "packet.h"
#include <cstdio>
#include <cstring>

SessionManager* g_sessionMgr = nullptr;

static void BuildAndSend(SOCKET sock, uint8_t pktType, const void* body, uint16_t bodyLen) {
    char buf[256];
    uint16_t netSize = htons(bodyLen);
    memcpy(buf, &netSize, 2);
    buf[2] = static_cast<char>(pktType);
    if (body && bodyLen > 0)
        memcpy(buf + 3, body, bodyLen);
    if (send(sock, buf, 3 + static_cast<int>(bodyLen), 0) == SOCKET_ERROR)
        printf("[BuildAndSend] type=%u send 실패: %d\n",
               static_cast<unsigned>(pktType), WSAGetLastError());
}

void SessionManager::Init() {
    m_sessions[0]  = nullptr;
    m_sessions[1]  = nullptr;
    m_matchStarted = false;
    m_seqInitialized[0] = m_seqInitialized[1] = false;
    memset(m_lastSeq, 0, sizeof(m_lastSeq));
    memset(m_latest,  0, sizeof(m_latest));
    m_sendSeq     = 0;
    m_sendStarted = false;
    m_hp[0] = m_hp[1] = MAX_HP;
    m_pendingSender    = -1;
    m_hitReportLogged  = false;
    memset(&m_pendingReport,  0, sizeof(m_pendingReport));
    memset(m_pendingStates,   0, sizeof(m_pendingStates));
    m_spawnKnown[0] = m_spawnKnown[1] = false;
    memset(m_spawnX, 0, sizeof(m_spawnX));
    m_winCount[0] = m_winCount[1] = 0;
    m_round     = 0;
    m_roundOver = false;
    m_roundEndAt = 0;
    m_judgeResetPending = false;
    m_roundStartAt = 0;
    m_pauseStartAt = 0;
    m_lastTickAt[0] = m_lastTickAt[1] = 0;
    m_reserved[0] = m_reserved[1] = false;
    m_reserveUntil[0] = m_reserveUntil[1] = 0;
    m_slotIp[0] = m_slotIp[1] = 0;
    m_matchChars[0] = m_matchChars[1] = 0;
    InitializeCriticalSection(&m_stateLock);
    InitializeCriticalSection(&m_sessionLock);
    InitializeCriticalSection(&m_judgeLock);
    m_initialized = true;
}

void SessionManager::Destroy() {
    if (!m_initialized) return;

    // 모든 세션 소켓을 닫아 recv 스레드를 깨운다
    EnterCriticalSection(&m_sessionLock);
    for (int i = 0; i < 2; i++) {
        if (m_sessions[i]) {
            m_sessions[i]->Close();
            m_sessions[i] = nullptr;
        }
    }
    LeaveCriticalSection(&m_sessionLock);

    Sleep(200); // recv 스레드 정리 대기
    DeleteCriticalSection(&m_judgeLock);
    DeleteCriticalSection(&m_sessionLock);
    DeleteCriticalSection(&m_stateLock);
    m_initialized = false;
}

int SessionManager::Add(ClientSession* session) {
    EnterCriticalSection(&m_sessionLock);
    int slot = -1;
    unsigned long ip = session->GetAddr().sin_addr.s_addr;
    for (int i = 0; i < 2; i++) {
        if (!m_sessions[i]) {
            // 재접속 대기 중인 자리는 원래 IP 로 들어온 접속만 받는다
            if (m_reserved[i] && m_slotIp[i] != ip) continue;
            m_sessions[i] = session;
            m_slotIp[i]   = ip;
            slot = i;
            break;
        }
    }
    LeaveCriticalSection(&m_sessionLock);
    return slot;
}

void SessionManager::Remove(int playerNum, bool graceful) {
    if (playerNum < 0 || playerNum >= 2) return;
    bool allGone = false;
    bool reserve = false;
    EnterCriticalSection(&m_sessionLock);
    m_sessions[playerNum] = nullptr; // 메모리 해제는 RecvThreadProc 에서
    int other = 1 - playerNum;
    // 경기 중 퇴장 패킷 없이 끊기면 상대가 남아 있는 동안 자리를 지킨다
    if (!graceful && m_matchStarted && m_sessions[other] && m_sessions[other]->IsAlive()) {
        m_reserved[playerNum]     = true;
        m_reserveUntil[playerNum] = GetTickCount64() + RECONNECT_WAIT_MS;
        reserve = true;
    }
    if (!m_sessions[0] && !m_sessions[1]) {
        m_matchStarted = false;
        m_reserved[0] = m_reserved[1] = false;
        allGone = true;
        printf("[SessionManager] 모든 플레이어 퇴장 — 경기 상태 초기화\n");
    }
    LeaveCriticalSection(&m_sessionLock);
    if (allGone) {
        EnterCriticalSection(&m_stateLock);
        m_seqInitialized[0] = m_seqInitialized[1] = false;
        memset(m_lastSeq, 0, sizeof(m_lastSeq));
        memset(m_latest,  0, sizeof(m_latest));
        m_hp[0] = m_hp[1] = MAX_HP;
        m_pendingSender = -1;
        memset(&m_pendingReport, 0, sizeof(m_pendingReport));
        memset(m_pendingStates,  0, sizeof(m_pendingStates));
        m_spawnKnown[0] = m_spawnKnown[1] = false;
        memset(m_spawnX, 0, sizeof(m_spawnX));
        m_winCount[0] = m_winCount[1] = 0;
        m_round     = 0;
        m_roundOver = false;
        m_roundEndAt = 0;
        m_judgeResetPending = false;
        m_roundStartAt = 0;
        m_pauseStartAt = 0;
        m_lastTickAt[0] = m_lastTickAt[1] = 0;
        LeaveCriticalSection(&m_stateLock);
    }
    if (reserve) {
        EnterCriticalSection(&m_stateLock);
        if (m_pauseStartAt == 0) m_pauseStartAt = GetTickCount64();
        LeaveCriticalSection(&m_stateLock);
        printf("[Reconnect] Player %d 비정상 종료 — %d초 동안 재접속 대기\n",
               playerNum, (int)(RECONNECT_WAIT_MS / 1000));
    }
    printf("[SessionManager] Player %d 접속 종료\n", playerNum);
}

void SessionManager::ResumeIfReconnect(int playerNum) {
    if (playerNum < 0 || playerNum >= 2) return;
    bool    resume   = false;
    SOCKET  sock     = INVALID_SOCKET;
    uint8_t chars[2] = {};
    EnterCriticalSection(&m_sessionLock);
    if (m_reserved[playerNum] && m_sessions[playerNum] && m_sessions[playerNum]->IsAlive()) {
        m_reserved[playerNum] = false;
        sock     = m_sessions[playerNum]->GetSock();
        chars[0] = m_matchChars[0];
        chars[1] = m_matchChars[1];
        resume   = true;
    }
    LeaveCriticalSection(&m_sessionLock);
    if (!resume) return;

    EnterCriticalSection(&m_stateLock);
    // 새로 켠 게임은 순번이 0 부터라 기존 순번을 버린다
    m_seqInitialized[playerNum] = false;
    m_lastTickAt[playerNum]     = 0;
    if (m_pauseStartAt != 0) {
        ULONGLONG paused = GetTickCount64() - m_pauseStartAt;
        if (m_roundStartAt != 0) m_roundStartAt += paused;
        if (m_roundEndAt   != 0) m_roundEndAt   += paused;
        m_pauseStartAt = 0;
    }
    LeaveCriticalSection(&m_stateLock);

    MatchStartBody body;
    body.charNum[0] = chars[0];
    body.charNum[1] = chars[1];
    BuildAndSend(sock, PKT_MATCH_START, &body, static_cast<uint16_t>(sizeof(body)));
    printf("[Reconnect] Player %d 재접속 — 경기 재개\n", playerNum);
}

void SessionManager::SendAssign(int playerNum) {
    SOCKET sock = INVALID_SOCKET;
    EnterCriticalSection(&m_sessionLock);
    if (m_sessions[playerNum] && m_sessions[playerNum]->IsAlive())
        sock = m_sessions[playerNum]->GetSock();
    LeaveCriticalSection(&m_sessionLock);

    if (sock != INVALID_SOCKET) {
        AssignBody body;
        body.player = static_cast<uint8_t>(playerNum);
        BuildAndSend(sock, PKT_ASSIGN, &body, static_cast<uint16_t>(sizeof(body)));
        printf("[Assign] Player %d 번호 통보\n", playerNum);
    }
}

void SessionManager::OnCharSelected(int playerNum, uint8_t charNum) {
    printf("[SessionManager] Player %d 캐릭터 %u 선택 완료\n", playerNum, charNum);

    SOCKET      socks[2]  = { INVALID_SOCKET, INVALID_SOCKET };
    uint8_t     chars[2]  = { 0, 0 };
    bool        doSend    = false;

    EnterCriticalSection(&m_sessionLock);
    if (!m_matchStarted) {
        bool bothReady = true;
        for (int i = 0; i < 2; i++) {
            if (!m_sessions[i] || !m_sessions[i]->IsAlive() || m_sessions[i]->GetCharNum() < 0) {
                bothReady = false;
                break;
            }
            socks[i] = m_sessions[i]->GetSock();
            chars[i] = static_cast<uint8_t>(m_sessions[i]->GetCharNum());
        }
        if (bothReady) {
            m_matchStarted = true;
            m_matchChars[0] = chars[0];
            m_matchChars[1] = chars[1];
            doSend = true;
        }
    }
    LeaveCriticalSection(&m_sessionLock);

    if (doSend) {
        EnterCriticalSection(&m_stateLock);
        m_hp[0] = m_hp[1] = MAX_HP;
        m_winCount[0] = m_winCount[1] = 0;
        m_round     = 1;
        m_roundOver = false;
        m_roundEndAt = 0;
        m_judgeResetPending = true;
        m_roundStartAt = GetTickCount64();
        LeaveCriticalSection(&m_stateLock);

        MatchStartBody body;
        body.charNum[0] = chars[0];
        body.charNum[1] = chars[1];
        BuildAndSend(socks[0], PKT_MATCH_START, &body, static_cast<uint16_t>(sizeof(body)));
        BuildAndSend(socks[1], PKT_MATCH_START, &body, static_cast<uint16_t>(sizeof(body)));
        printf("[SessionManager] MATCH_START 전송 (1P=%u, 2P=%u)\n", chars[0], chars[1]);
    }
}

void SessionManager::SendTo(int playerNum, const char* buf, int len) {
    if (playerNum < 0 || playerNum >= 2) return;

    // 잠금 안에서 소켓 핸들만 복사
    SOCKET sock = INVALID_SOCKET;
    EnterCriticalSection(&m_sessionLock);
    if (m_sessions[playerNum] && m_sessions[playerNum]->IsAlive())
        sock = m_sessions[playerNum]->GetSock();
    LeaveCriticalSection(&m_sessionLock);

    // 잠금 밖에서 send
    if (sock != INVALID_SOCKET) {
        if (send(sock, buf, len, 0) == SOCKET_ERROR)
            printf("[SendTo] Player %d send 실패: %d\n", playerNum, WSAGetLastError());
    }
}

void SessionManager::SendToAll(const char* buf, int len) {
    // 잠금 안에서 소켓 핸들만 복사
    SOCKET socks[2] = { INVALID_SOCKET, INVALID_SOCKET };
    EnterCriticalSection(&m_sessionLock);
    for (int i = 0; i < 2; i++) {
        if (m_sessions[i] && m_sessions[i]->IsAlive())
            socks[i] = m_sessions[i]->GetSock();
    }
    LeaveCriticalSection(&m_sessionLock);

    // 잠금 밖에서 send
    for (int i = 0; i < 2; i++) {
        if (socks[i] != INVALID_SOCKET) {
            if (send(socks[i], buf, len, 0) == SOCKET_ERROR)
                printf("[SendToAll] Player %d send 실패: %d\n", i, WSAGetLastError());
        }
    }
}

void SessionManager::OnTickReceived(int playerNum, const TickC2SBody& body, const sockaddr_in& from) {
    bool alive = false;
    EnterCriticalSection(&m_sessionLock);
    if (m_sessions[playerNum] && m_sessions[playerNum]->IsAlive() &&
        m_sessions[playerNum]->GetAddr().sin_addr.s_addr == from.sin_addr.s_addr) {
        m_sessions[playerNum]->SetUdpAddr(from);
        alive = true;
    }
    LeaveCriticalSection(&m_sessionLock);
    // 자리에 세션이 없거나(퇴장 뒤 늦게 도착한 틱) TCP 접속 IP 와 다르면 상태를 건드리지 않는다
    if (!alive) return;

    EnterCriticalSection(&m_stateLock);
    m_lastTickAt[playerNum] = GetTickCount64();
    bool firstPacket = !m_seqInitialized[playerNum];
    bool isNew = firstPacket ||
                 ((uint16_t)(body.seq - m_lastSeq[playerNum]) < 0x8000u);
    if (isNew) {
        m_seqInitialized[playerNum] = true;
        m_lastSeq[playerNum]        = body.seq;
        m_latest[playerNum].x       = body.x;
        m_latest[playerNum].y       = body.y;
        m_latest[playerNum].face    = body.face;
        m_latest[playerNum].state   = body.state;
        m_latest[playerNum].frame   = body.frame;
        m_latest[playerNum].flag    = body.flag;
        if (firstPacket && !m_spawnKnown[playerNum]) {
            m_spawnX[playerNum]     = body.x;
            m_spawnKnown[playerNum] = true;
        }
    }
    LeaveCriticalSection(&m_stateLock);

    if (firstPacket && isNew)
        printf("[UdpRecvLoop] Player %d 첫 틱 수신 (seq=%u)\n", playerNum, (unsigned)body.seq);
}

void SessionManager::BroadcastTick(SOCKET udpSock) {
    // m_stateLock: m_latest, m_hp, m_seqInitialized 복사
    PlayerState states[2];
    uint8_t     hp[2];
    bool        stateValid[2];
    EnterCriticalSection(&m_stateLock);
    memcpy(states, m_latest, sizeof(states));
    hp[0]         = m_hp[0];
    hp[1]         = m_hp[1];
    stateValid[0] = m_seqInitialized[0];
    stateValid[1] = m_seqInitialized[1];
    uint16_t timeLeft = TimeLeftLocked();
    LeaveCriticalSection(&m_stateLock);

    // m_sessionLock: matchStarted + UDP 주소 복사
    bool matchStarted = false;
    sockaddr_in addrs[2]{};
    bool hasAddr[2]{};
    bool reserved[2]{};
    EnterCriticalSection(&m_sessionLock);
    matchStarted = m_matchStarted;
    reserved[0] = m_reserved[0];
    reserved[1] = m_reserved[1];
    for (int i = 0; i < 2; i++) {
        if (m_sessions[i] && m_sessions[i]->HasUdpAddr()) {
            addrs[i]   = m_sessions[i]->GetUdpAddr();
            hasAddr[i] = true;
        }
    }
    LeaveCriticalSection(&m_sessionLock);

    if (!matchStarted) return;
    if (!stateValid[0] || !stateValid[1]) return;
    // 한 명이 나갔으면 틱을 멈춘다. 남은 쪽은 수신 끊김으로 경기 종료를 감지한다
    // 재접속 대기 중인 자리는 예외 — 남은 쪽이 첫 화면으로 나가지 않게 계속 보낸다
    for (int i = 0; i < 2; i++)
        if (!hasAddr[i] && !reserved[i]) return;

    if (!m_sendStarted) {
        m_sendStarted = true;
        printf("[TickSendLoop] 브로드캐스트 시작\n");
    }

    TickS2CBody body{};
    body.seq      = m_sendSeq++;
    body.p[0]     = states[0];
    body.p[1]     = states[1];
    body.hp[0]    = hp[0];
    body.hp[1]    = hp[1];
    body.timeLeft = timeLeft;
    body.Hton();

    char buf[sizeof(PacketHeader) + sizeof(TickS2CBody)];
    uint16_t netSize = htons((uint16_t)sizeof(TickS2CBody));
    memcpy(buf, &netSize, 2);
    buf[2] = static_cast<char>(PKT_TICK_S2C);
    memcpy(buf + sizeof(PacketHeader), &body, sizeof(TickS2CBody));

    for (int i = 0; i < 2; i++) {
        if (!hasAddr[i]) continue;
        if (sendto(udpSock, buf, (int)sizeof(buf), 0,
                   reinterpret_cast<const sockaddr*>(&addrs[i]),
                   sizeof(addrs[i])) == SOCKET_ERROR) {
            printf("[TickSendLoop] Player %d sendto 실패: %d\n", i, WSAGetLastError());
        }
    }
}

void SessionManager::OnHitReport(int senderNum, const HitReportBody& report) {
    int attackerNum = static_cast<int>(report.attacker);
    int defenderNum = static_cast<int>(report.victim);
    if (attackerNum < 0 || attackerNum >= 2 || defenderNum < 0 || defenderNum >= 2) return;

    if (!m_hitReportLogged) {
        m_hitReportLogged = true;
        printf("[OnHitReport] Player %d 피격 보고 수신\n", senderNum);
    }

    // 두 수신 스레드가 동시에 보고해도 보고 하나를 끝까지 처리한 뒤 다음 것을 받는다
    EnterCriticalSection(&m_judgeLock);
    EnterCriticalSection(&m_stateLock);
    // 라운드 종료 중이거나 재접속 대기 중이면 피격 보고를 버린다
    if (m_roundOver || m_pauseStartAt != 0) {
        LeaveCriticalSection(&m_stateLock);
        LeaveCriticalSection(&m_judgeLock);
        return;
    }
    bool resetJudge = m_judgeResetPending;
    m_judgeResetPending = false;
    m_pendingReport = report;
    memcpy(m_pendingStates, m_latest, sizeof(m_pendingStates));
    m_pendingSender = senderNum;
    LeaveCriticalSection(&m_stateLock);

    if (resetJudge) m_judge.ResetRound();
    m_judge.HandleReport(attackerNum, defenderNum);
    m_judge.Verify();
    LeaveCriticalSection(&m_judgeLock);
}

bool SessionManager::GetPendingReport(HitReportBody& out) {
    EnterCriticalSection(&m_stateLock);
    bool has = (m_pendingSender != -1);
    if (has) out = m_pendingReport;
    LeaveCriticalSection(&m_stateLock);
    return has;
}

bool SessionManager::GetPendingState(int playerNum, PlayerState& out) {
    if (playerNum < 0 || playerNum >= 2) return false;
    EnterCriticalSection(&m_stateLock);
    out = m_pendingStates[playerNum];
    LeaveCriticalSection(&m_stateLock);
    return true;
}

int SessionManager::GetPendingSender() {
    EnterCriticalSection(&m_stateLock);
    int s = m_pendingSender;
    LeaveCriticalSection(&m_stateLock);
    return s;
}

void SessionManager::SendHitResult(int playerNum, const HitResultBody& body) {
    HitResultBody toSend = body;
    toSend.Hton();

    if (playerNum == -1) {
        SOCKET socks[2] = { INVALID_SOCKET, INVALID_SOCKET };
        EnterCriticalSection(&m_sessionLock);
        for (int i = 0; i < 2; i++) {
            if (m_sessions[i] && m_sessions[i]->IsAlive())
                socks[i] = m_sessions[i]->GetSock();
        }
        LeaveCriticalSection(&m_sessionLock);
        for (int i = 0; i < 2; i++) {
            if (socks[i] != INVALID_SOCKET)
                BuildAndSend(socks[i], PKT_HIT_RESULT, &toSend,
                             static_cast<uint16_t>(sizeof(toSend)));
        }
    } else {
        if (playerNum < 0 || playerNum >= 2) return;
        SOCKET sock = INVALID_SOCKET;
        EnterCriticalSection(&m_sessionLock);
        if (m_sessions[playerNum] && m_sessions[playerNum]->IsAlive())
            sock = m_sessions[playerNum]->GetSock();
        LeaveCriticalSection(&m_sessionLock);
        if (sock != INVALID_SOCKET)
            BuildAndSend(sock, PKT_HIT_RESULT, &toSend,
                         static_cast<uint16_t>(sizeof(toSend)));
    }
}

void SessionManager::OnHitVerified(int attackerNum, int defenderNum,
                                    uint8_t damage, bool guarded) {
    if (attackerNum < 0 || attackerNum >= 2) return;
    if (defenderNum < 0 || defenderNum >= 2) return;
    if (attackerNum == defenderNum) return;

    // m_sessionLock: m_matchStarted 복사 후 즉시 해제
    bool matchStarted = false;
    EnterCriticalSection(&m_sessionLock);
    matchStarted = m_matchStarted;
    LeaveCriticalSection(&m_sessionLock);
    if (!matchStarted) return;

    // m_stateLock: 체력 차감, 라운드 종료 판정, 결과값 복사 후 즉시 해제
    uint8_t  finalDamage   = 0;
    uint8_t  remainHp      = 0;
    int16_t  attackerX     = 0;
    int16_t  victimX       = 0;
    bool     roundJustEnded = false;
    RoundEndBody reBody{};
    uint8_t  roundNum       = 0;

    EnterCriticalSection(&m_stateLock);
    if (m_hp[defenderNum] == 0 || m_roundOver) {
        LeaveCriticalSection(&m_stateLock);
        return;
    }
    // 가드한 공격은 체력을 깎지 않는다 (넉백만 적용)
    if (guarded) damage = 0;
    finalDamage = (damage > m_hp[defenderNum]) ? m_hp[defenderNum] : damage;
    m_hp[defenderNum] -= finalDamage;
    remainHp  = m_hp[defenderNum];
    attackerX = m_latest[attackerNum].x;
    victimX   = m_latest[defenderNum].x;
    if (remainHp == 0)
        roundJustEnded = EndRoundLocked(attackerNum, reBody, roundNum);
    LeaveCriticalSection(&m_stateLock);

    // 두 락 모두 해제된 상태에서 패킷 생성 및 송신
    int16_t knockMag = guarded ? KNOCK_GUARD : KNOCK_HIT;
    int16_t knockX   = (attackerX > victimX)
                           ? static_cast<int16_t>(-knockMag)
                           : knockMag;

    printf("[OnHitVerified] P%d → P%d 데미지 %d, 남은 체력 %d\n",
           attackerNum, defenderNum, (int)finalDamage, (int)remainHp);

    // 1. PKT_HIT_RESULT 먼저
    HitResultBody result{};
    result.victim   = static_cast<uint8_t>(defenderNum);
    result.attacker = static_cast<uint8_t>(attackerNum);
    result.damage   = finalDamage;
    result.hp       = remainHp;
    result.knockX   = knockX;
    SendHitResult(-1, result);

    // 2. PKT_ROUND_END — HitResult 다음
    if (roundJustEnded)
        SendRoundEnd(reBody, roundNum);
}

// m_stateLock 을 잡은 상태에서 호출
bool SessionManager::EndRoundLocked(int winner, RoundEndBody& out, uint8_t& roundNum) {
    if (m_roundOver) return false;
    m_roundOver  = true;
    m_roundEndAt = GetTickCount64();
    if (winner == 0 || winner == 1)
        m_winCount[winner]++;
    out.winner      = static_cast<uint8_t>(winner);
    out.winCount[0] = m_winCount[0];
    out.winCount[1] = m_winCount[1];
    out.matchOver   = (m_winCount[0] >= 2 || m_winCount[1] >= 2) ? 1 : 0;
    roundNum        = m_round;
    return true;
}

// 두 락 모두 해제된 상태에서 호출
void SessionManager::SendRoundEnd(const RoundEndBody& body, uint8_t roundNum) {
    if (body.winner == 2)
        printf("[RoundEnd] 라운드 %d 무승부 (%d:%d) 매치종료=%d\n",
               (int)roundNum, (int)body.winCount[0], (int)body.winCount[1], (int)body.matchOver);
    else
        printf("[RoundEnd] 라운드 %d 승자 P%d (%d:%d) 매치종료=%d\n",
               (int)roundNum, (int)body.winner,
               (int)body.winCount[0], (int)body.winCount[1], (int)body.matchOver);

    RoundEndBody toSend = body;
    toSend.Hton();

    SOCKET socks[2] = { INVALID_SOCKET, INVALID_SOCKET };
    EnterCriticalSection(&m_sessionLock);
    for (int i = 0; i < 2; i++) {
        if (m_sessions[i] && m_sessions[i]->IsAlive())
            socks[i] = m_sessions[i]->GetSock();
    }
    LeaveCriticalSection(&m_sessionLock);

    for (int i = 0; i < 2; i++) {
        if (socks[i] != INVALID_SOCKET)
            BuildAndSend(socks[i], PKT_ROUND_END, &toSend,
                         static_cast<uint16_t>(sizeof(toSend)));
    }
}

// m_stateLock 을 잡은 상태에서 호출
uint16_t SessionManager::TimeLeftLocked() const {
    if (m_roundStartAt == 0)
        return static_cast<uint16_t>(ROUND_TIME_MS / 1000);
    ULONGLONG ref     = m_roundOver ? m_roundEndAt
                      : (m_pauseStartAt != 0 ? m_pauseStartAt : GetTickCount64());
    ULONGLONG elapsed = (ref > m_roundStartAt) ? ref - m_roundStartAt : 0;
    if (elapsed >= ROUND_TIME_MS) return 0;
    return static_cast<uint16_t>((ROUND_TIME_MS - elapsed + 999) / 1000);
}

void SessionManager::CheckRoundTransition() {
    bool matchStarted = false;
    EnterCriticalSection(&m_sessionLock);
    matchStarted = m_matchStarted;
    LeaveCriticalSection(&m_sessionLock);
    if (!matchStarted) return;

    ULONGLONG now = GetTickCount64();

    // 재접속 대기 시간이 지나면 남은 쪽 승리로 매치 종료
    int expired = -1;
    EnterCriticalSection(&m_sessionLock);
    for (int i = 0; i < 2; i++) {
        if (m_reserved[i] && now >= m_reserveUntil[i]) {
            m_reserved[i] = false;
            expired = i;
        }
    }
    LeaveCriticalSection(&m_sessionLock);
    if (expired >= 0) {
        int          winner = 1 - expired;
        RoundEndBody reBody{};
        uint8_t      reRound = 0;
        EnterCriticalSection(&m_stateLock);
        m_pauseStartAt     = 0;
        m_roundOver        = false;
        m_winCount[winner] = 1;
        bool ended = EndRoundLocked(winner, reBody, reRound);
        LeaveCriticalSection(&m_stateLock);
        printf("[Reconnect] Player %d 재접속 시간 초과 — P%d 승리로 경기 종료\n", expired, winner);
        if (ended) SendRoundEnd(reBody, reRound);
        return;
    }

    // 틱이 끊긴 플레이어는 서버에서 연결을 끊는다 (와이파이 끊김처럼 TCP 가 바로 안 끊기는 경우)
    bool lost[2] = {};
    EnterCriticalSection(&m_stateLock);
    bool paused = (m_pauseStartAt != 0);
    for (int i = 0; i < 2; i++)
        lost[i] = m_seqInitialized[i] && m_lastTickAt[i] != 0 && now - m_lastTickAt[i] >= TICK_LOST_MS;
    LeaveCriticalSection(&m_stateLock);
    for (int i = 0; i < 2; i++) {
        if (!lost[i]) continue;
        SOCKET s = INVALID_SOCKET;
        EnterCriticalSection(&m_sessionLock);
        if (m_sessions[i] && m_sessions[i]->IsAlive()) s = m_sessions[i]->GetSock();
        LeaveCriticalSection(&m_sessionLock);
        if (s != INVALID_SOCKET) {
            EnterCriticalSection(&m_stateLock);
            m_lastTickAt[i] = 0;
            LeaveCriticalSection(&m_stateLock);
            printf("[Reconnect] Player %d 틱 수신 끊김 — 연결 종료\n", i);
            shutdown(s, SD_BOTH);
        }
    }

    // 재접속 대기 중에는 라운드 시계와 전환을 멈춘다
    if (paused) return;

    // 시간 초과 판정
    bool         timeUp      = false;
    RoundEndBody timeUpBody{};
    uint8_t      timeUpRound = 0;
    uint8_t      timeUpHp[2] = {};
    EnterCriticalSection(&m_stateLock);
    if (!m_roundOver && m_roundStartAt != 0 &&
        GetTickCount64() - m_roundStartAt >= ROUND_TIME_MS) {
        int winner = (m_hp[0] > m_hp[1]) ? 0 : (m_hp[1] > m_hp[0]) ? 1 : 2;
        timeUpHp[0] = m_hp[0];
        timeUpHp[1] = m_hp[1];
        timeUp = EndRoundLocked(winner, timeUpBody, timeUpRound);
    }
    LeaveCriticalSection(&m_stateLock);
    if (timeUp) {
        printf("[TimeUp] 라운드 %d 시간 종료 P0 체력 %d, P1 체력 %d\n",
               (int)timeUpRound, (int)timeUpHp[0], (int)timeUpHp[1]);
        SendRoundEnd(timeUpBody, timeUpRound);
        return;
    }

    bool    shouldStart = false;
    uint8_t newRound    = 0;
    int16_t spawnX[2]   = {};

    EnterCriticalSection(&m_stateLock);
    bool matchOver = (m_winCount[0] >= 2 || m_winCount[1] >= 2);
    if (m_roundOver && !matchOver) {
        ULONGLONG now = GetTickCount64();
        if (now - m_roundEndAt >= ROUND_INTERVAL_MS) {
            m_hp[0] = m_hp[1] = MAX_HP;
            m_round++;
            m_roundOver  = false;
            newRound     = m_round;
            spawnX[0]    = m_spawnX[0];
            spawnX[1]    = m_spawnX[1];
            shouldStart  = true;
            m_judgeResetPending = true;
            m_roundStartAt = now;
        }
    }
    LeaveCriticalSection(&m_stateLock);

    if (!shouldStart) return;

    SOCKET socks[2] = { INVALID_SOCKET, INVALID_SOCKET };
    EnterCriticalSection(&m_sessionLock);
    for (int i = 0; i < 2; i++) {
        if (m_sessions[i] && m_sessions[i]->IsAlive())
            socks[i] = m_sessions[i]->GetSock();
    }
    LeaveCriticalSection(&m_sessionLock);

    printf("[RoundStart] 라운드 %d 시작\n", (int)newRound);

    RoundStartBody rsBody{};
    rsBody.startX[0] = spawnX[0];
    rsBody.startX[1] = spawnX[1];
    rsBody.hp[0]     = MAX_HP;
    rsBody.hp[1]     = MAX_HP;
    rsBody.round     = newRound;
    rsBody.Hton();

    for (int i = 0; i < 2; i++) {
        if (socks[i] != INVALID_SOCKET)
            BuildAndSend(socks[i], PKT_ROUND_START, &rsBody,
                         static_cast<uint16_t>(sizeof(rsBody)));
    }
}
