/**
 * WebSocket Context Provider for Real-time Notifications
 */

import { createContext, useContext, useEffect, useRef, useState, useCallback } from 'react';
import { toast } from 'sonner';

const WebSocketContext = createContext(null);

export const useWebSocketContext = () => useContext(WebSocketContext);

const WS_RECONNECT_DELAY = 3000;
const WS_MAX_RECONNECT_ATTEMPTS = 5;
const WS_PING_INTERVAL = 30000;

export const WebSocketProvider = ({ children, token }) => {
  const wsRef = useRef(null);
  const reconnectAttempts = useRef(0);
  const reconnectTimeout = useRef(null);
  const pingInterval = useRef(null);

  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState(null);

  const handleNotification = useCallback((data) => {
    const { type, data: payload } = data;

    switch (type) {
      case 'payment_success':
        toast.success(payload?.message || 'Оплата прошла успешно!', {
          description: `Сумма: ${payload?.amount?.toLocaleString()} $`
        });
        break;

      case 'certificate_ready':
        toast.success(payload?.message || 'Сертификат готов!', {
          description: `Сервер: ${payload?.server_name}`,
          action: {
            label: 'Открыть',
            onClick: () => window.location.href = '/my-vpns'
          }
        });
        break;

      case 'balance_updated':
        toast.info(payload?.message || 'Баланс обновлён', {
          description: payload?.reason
        });
        break;

      case 'trust_level_upgrade':
        toast.success(payload?.message || 'Уровень повышен!', {
          description: `Теперь вы можете приглашать до ${payload?.max_invites} человек`,
          duration: 5000
        });
        break;

      case 'invitation_accepted':
        toast.success(payload?.message || 'Приглашение принято!', {
          action: {
            label: 'Профиль',
            onClick: () => window.location.href = '/club'
          }
        });
        break;

      case 'referral_bonus':
        toast.success(payload?.message || 'Бонус получен!', {
          description: `+${payload?.bonus_amount?.toLocaleString()} $`,
          duration: 5000
        });
        break;

      case 'auto_topup_success':
        toast.success('Баланс пополнен', {
          description: `+${payload?.amount?.toLocaleString()} $`
        });
        break;

      case 'auto_topup_failed':
        toast.error('Автопополнение не удалось', {
          description: payload?.reason,
          action: {
            label: 'Настройки',
            onClick: () => window.location.href = '/cards'
          }
        });
        break;

      case 'certificate_expiring':
        toast.warning('Сертификат скоро истечёт', {
          description: `${payload?.server_name} - осталось ${payload?.days_left} дней`,
          duration: 10000,
          action: {
            label: 'Продлить',
            onClick: () => window.location.href = '/'
          }
        });
        break;

      default:
        if (payload?.message && type !== 'connected') {
          toast.info(payload.message);
        }
    }
  }, []);

  const connect = useCallback(() => {
    if (!token) return;

    // Build WebSocket URL
    const backendUrl = new URL(process.env.REACT_APP_BACKEND_URL || window.location.origin);
    backendUrl.protocol = backendUrl.protocol === 'https:' ? 'wss:' : 'ws:';
    backendUrl.pathname = '/api/ws/user';
    backendUrl.search = new URLSearchParams({ token }).toString();
    backendUrl.hash = '';
    const wsUrl = backendUrl.toString();

    console.log('Connecting to WebSocket:', wsUrl.replace(token, 'TOKEN'));

    try {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        console.log('WebSocket connected');
        setIsConnected(true);
        reconnectAttempts.current = 0;

        // Start ping interval
        pingInterval.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send('ping');
          }
        }, WS_PING_INTERVAL);
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          setLastMessage(data);

          if (data.type !== 'connected' && data.type !== 'pong') {
            handleNotification(data);
          }
        } catch (e) {
          // Plain text message (pong)
        }
      };

      ws.onclose = (event) => {
        console.log('WebSocket disconnected:', event.code, event.reason);
        setIsConnected(false);
        wsRef.current = null;

        // Clear ping interval
        if (pingInterval.current) {
          clearInterval(pingInterval.current);
        }

        // Auto reconnect
        if (reconnectAttempts.current < WS_MAX_RECONNECT_ATTEMPTS) {
          reconnectAttempts.current += 1;
          console.log(`WebSocket reconnecting... (attempt ${reconnectAttempts.current})`);
          reconnectTimeout.current = setTimeout(connect, WS_RECONNECT_DELAY);
        }
      };

      ws.onerror = (error) => {
        console.error('WebSocket error:', error);
      };

    } catch (error) {
      console.error('Failed to create WebSocket:', error);
    }
  }, [token, handleNotification]);

  const disconnect = useCallback(() => {
    if (reconnectTimeout.current) {
      clearTimeout(reconnectTimeout.current);
    }
    if (pingInterval.current) {
      clearInterval(pingInterval.current);
    }
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    setIsConnected(false);
  }, []);

  // Connect when token changes
  useEffect(() => {
    if (token) {
      connect();
    }
    return () => disconnect();
  }, [token, connect, disconnect]);

  const value = {
    isConnected,
    lastMessage
  };

  return (
    <WebSocketContext.Provider value={value}>
      {children}
    </WebSocketContext.Provider>
  );
};

export default WebSocketProvider;
