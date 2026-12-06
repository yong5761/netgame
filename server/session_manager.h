#pragma once
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <cstdint>
#include "client_session.h"
#include "packet.h"
#include "hit_judge.h"

class SessionManager {
public:
    static const uint8_t   MAX_HP           = 100;
    static const int16_t   KNOCK_GUARD       = 12;
    static const int16_t   KNOCK_HIT         = 40;
    static const ULONGLONG ROUND_INTERVAL_MS = 3000;
    static const ULONGLONG ROUND_TIME_MS     = 60000;
    static const ULONGLONG RECONNECT_WAIT_MS = 15000;
    static const ULONGLONG TICK_LOST_MS      = 5000;
    void Init();
    void Destroy();

    int  Add(ClientSession* session);
    void Remove(int playerNum, bool graceful);
    void ResumeIfReconnect(int playerNum);
    void SendTo(int playerNum, const char* buf, int len);
    void SendToAll(const char* buf, int len);
    void SendAssign(int playerNum);
    void OnCharSelected(int playerNum, uint8_t charNum);
    void OnTickReceived(int playerNum, const TickC2SBody& body, const sockaddr_in& from);
    void BroadcastTick(SOCKET udpSock);
    void OnHitReport(int senderNum, const HitReportBody& report);
    bool GetPendingReport(HitReportBody& out);
    bool GetPendingState(int playerNum, PlayerState& out);
    int  GetPendingSender();
    void SendHitResult(int playerNum, const HitResultBody& body);
    void OnHitVerified(int attackerNum, int defenderNum,
                       uint8_t damage, bool guarded);
    void CheckRoundTransition();

private:
    bool     EndRoundLocked(int winner, RoundEndBody& out, uint8_t& roundNum);
    void     SendRoundEnd(const RoundEndBody& body, uint8_t roundNum);
    uint16_t TimeLeftLocked() const;

    ClientSession*   m_sessions[2];
    CRITICAL_SECTION m_sessionLock;
    bool             m_initialized  = false;
    bool             m_matchStarted = false;

    PlayerState      m_latest[2];
    uint16_t         m_lastSeq[2];
    bool             m_seqInitialized[2];
    CRITICAL_SECTION m_stateLock;
    CRITICAL_SECTION m_judgeLock;   // 피격 처리 전체를 한 번에 하나씩. 잡는 순서: m_judgeLock → m_stateLock

    uint16_t         m_sendSeq;
    bool             m_sendStarted;
    uint8_t          m_hp[2];

    HitJudge         m_judge;
    HitReportBody    m_pendingReport;
    PlayerState      m_pendingStates[2];
    int              m_pendingSender;
    bool             m_hitReportLogged;

    int16_t          m_spawnX[2];
    bool             m_spawnKnown[2];

    uint8_t          m_winCount[2];
    uint8_t          m_round;
    bool             m_roundOver;
    ULONGLONG        m_roundEndAt;
    bool             m_judgeResetPending;
    ULONGLONG        m_roundStartAt;
    ULONGLONG        m_pauseStartAt;
    ULONGLONG        m_lastTickAt[2];

    // 재접속 대기 (m_sessionLock)
    bool             m_reserved[2];
    ULONGLONG        m_reserveUntil[2];
    unsigned long    m_slotIp[2];
    uint8_t          m_matchChars[2];
};

extern SessionManager* g_sessionMgr;
