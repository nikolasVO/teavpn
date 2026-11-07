export interface User {
  id: string;
  name: string;
  avatarUrl?: string;
  telegramUsername?: string;
  email?: string;
  createdAt: string;
  isDemo: boolean;
}

export interface TelegramAuthResult {
  user: User;
  token: string;
  expiresAt: string;
}
