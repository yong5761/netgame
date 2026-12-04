import socket
import threading
import queue
import struct

import threading
import net_state
import packet

# 네트워크 통신 클래스
class NetClient:
 def __init__(self):
  self.tcp_socket = None
  self.udp_socket = None
  # 통신 중
  self.running = False
  # 통신 스레드
  self.tcp_thread = None
  self.udp_thread = None
  self.send_thread = None

  net_state.UDP_LOST_COUNT, net_state.UDP_RECV_COUNT = 0,0
  net_state.last_recv_seq = -1

 def connect(self, ip, port):
    try:

        net_state.server_ip = ip
        net_state.server_port = port
        # TCP 소켓 생성 및 연결
        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) # TIME-WAIT상태에서 즉시 연결 가능
        self.tcp_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1) # Nagle알고리즘 비활성화
        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1) # 연결 상태 확인
        self.tcp_socket.settimeout(5.0)
        try:
         self.tcp_socket.connect((ip, port))
        except socket.timeout:
         print("서버 연결 시간 초과")
        self.tcp_socket.settimeout(None)

        # UDP 소켓 생성 및 수신용 포트 할당
        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp_socket.bind(("", 0))

        self.running = True
        net_state.is_connected = True

        self.tcp_thread = threading.Thread(target=self._tcp_recv_loop, daemon=True)# TCP 수신 스레드
        self.udp_thread = threading.Thread(target=self._udp_recv_loop, daemon=True)# UDP 수신 스레드
        self.send_thread = threading.Thread(target=self._send_loop, daemon=True)# 송신 스레드

        self.tcp_thread.start()
        self.udp_thread.start()
        self.send_thread.start()

        return True
    # 연결 중 에러
    except OSError as e:
        print("서버 연결 실패:", e)
        self.disconnect()
        return False

 def disconnect(self):
     self.running = False
     net_state.is_connected = False

     for sock in (self.tcp_socket, self.udp_socket):# 소켓 닫기
         if sock:
             try:
                 sock.shutdown(socket.SHUT_RDWR)
             except OSError:
                 pass

             try:
                 sock.close()
             except OSError:
                 pass

     self.tcp_socket = None
     self.udp_socket = None

 def send_packet(self, pkt_type, body): # TCP
  if not net_state.is_connected or self.tcp_socket is None:
   return False
  if body is None:
   body = b''
  try:
   # 헤더 생성 (본문 크기 + 패킷 종류)
   header = packet.pack_header(len(body), pkt_type)
   send_data = header + body

   self.tcp_socket.sendall(send_data)# TCP 전송
   return True
  except OSError as e:
   print(f"TCP 전송 오류: {e}")
   return False

 def send_tick(self, body): # UDP
  if not net_state.is_connected or self.udp_socket is None:
   return False
  try:
   # 틱 패킷 헤더 생성
   header = packet.pack_header(len(body), packet.PKT_TICK_C2S)
   send_data = header + body

   self.udp_socket.sendto(send_data, (net_state.server_ip, net_state.server_port))# UDP 전송
   return True
  except OSError as e:
     print(f"UDP 전송 오류: {e}")
     return False

 def pop_packet(self):# 수신 큐에서 패킷 가져오기
 # 가장 먼저 들어온 패킷 반환
    try:
     return net_state.recv_queue.get_nowait()
    except queue.Empty:
      return None
 def _recv_exact(self, size):# 헤더 받기
     data = bytearray()
     while len(data) < size:
         chunk = self.tcp_socket.recv(size - len(data))
         if not chunk:
             return None
         data.extend(chunk)
     return bytes(data)

 def _tcp_recv_loop(self):# TCP 수신 스레드용 함수
  while self.running:
     try:
         header = self._recv_exact(packet.HEADER_SIZE)
         if header is None:
             break
         size, pkt_type = packet.unpack_header(header)
         body = self._recv_exact(size) if size > 0 else b''
         if size > 0 and body is None:
             break
         net_state.recv_queue.put((pkt_type, body))
     except OSError:
         break
  self.disconnect()

 def _udp_recv_loop(self):# UDP 수신 스레드용 함수
  while self.running:
     try:
         # UDP 데이터그램 수신
         data, addr = self.udp_socket.recvfrom(65535)

         if len(data) < packet.HEADER_SIZE:
             continue

         header = data[:packet.HEADER_SIZE]
         body = data[packet.HEADER_SIZE:]

         size, pkt_type = packet.unpack_header(header)
         # 타입, 본문 크기 검사
         if len(body) != size or pkt_type != packet.PKT_TICK_S2C:
             continue
         # UDP 순번 검사 (2바이트, 빅 엔디안)
         seq = struct.unpack("!H", body[:2])[0]

         if net_state.last_recv_seq >= 0:
             diff = (seq - net_state.last_recv_seq) & 0xFFFF
             if not (0 < diff and diff < 0x8000):
                 continue
             net_state.UDP_LOST_COUNT += diff - 1

         net_state.last_recv_seq = seq
         net_state.UDP_RECV_COUNT += 1

         # 수신 큐에 저장
         net_state.recv_queue.put((pkt_type, body))
         if net_state.PERFOMANCE_RATE:
          self._log_loss_rate()
     except socket.timeout:
         continue

     except OSError as e:
         if self.running:
             print(f"UDP 수신 오류: {e}")
         break
 def _send_loop(self):# 발신
  while self.running or not net_state.send_queue.empty():
     try:
         # 송신 큐에서 데이터 가져오기
         pkt_type, body = net_state.send_queue.get(timeout=0.1)
         # TCP 전송
         if packet.PKT_JOIN <= pkt_type <= packet.PKT_LEAVE:
            self.send_packet(pkt_type, body)
         # UDP 전송
         elif pkt_type == packet.PKT_TICK_C2S:
            self.send_tick(body)
         else:
             print(f"잘못된 패킷 타입 번호: {pkt_type}")

     except queue.Empty:
         continue
     except Exception as e:
         print(f"송신 스레드 오류: {e}")

 def _log_loss_rate(self):

     total = net_state.UDP_LOST_COUNT + net_state.UDP_RECV_COUNT
     Lostmessage = ""
     intervalmessage = ""
     if total == 0:
         Lostmessage = "UDP Lost: 0%"
     else:
         Lostmessage = f"UDP Lost: {(net_state.UDP_LOST_COUNT / total * 100):.4f}%({net_state.UDP_LOST_COUNT}/{total})"

     if len(net_state.udp_intervals) > 0:
         # 모든 패킷이 들어온 시간을 기억하지 않는다.
         # udp_intervals에 남은 기록만으로 검사한다.
         # 패킷 수신 간격 오차
         errors = [abs(interval - net_state.EXPECTED_INTERVAL) for interval in net_state.udp_intervals]
         # 평균 오차
         avg_error = sum(errors) / len(errors) if errors else 0.0

         intervalmessage = f"{len(net_state.udp_intervals)},  UDP intervals Avg: {avg_error * 1000:.2f} ms"

         net_state.debug_code = Lostmessage, intervalmessage