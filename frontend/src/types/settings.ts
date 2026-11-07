export interface NotificationSettings {
  expiry: boolean;
  payments: boolean;
  news: boolean;
}

export interface UserSettings {
  name: string;
  email: string;
  telegramUsername: string;
  telegramLinked: boolean;
  notifications: NotificationSettings;
}
