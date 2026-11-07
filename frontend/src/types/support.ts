export type TicketStatus = "open" | "in_progress" | "resolved";

export type SupportTopicId = "vpn" | "pay" | "setup";

export interface SupportMessage {
  id: string;
  author: "user" | "support" | "system";
  text: string;
  createdAt: string;
}

export interface SupportTicket {
  id: string;
  number: string;
  topic: SupportTopicId;
  subject: string;
  status: TicketStatus;
  priority: "vip" | "standard";
  createdAt: string;
  updatedAt: string;
  messages: SupportMessage[];
  feedback?: TicketFeedback;
}

export type TicketRating = "up" | "down";

export interface TicketFeedbackInput {
  rating: TicketRating;
  reasons?: string[];
  comment?: string;
}

export interface TicketFeedback extends TicketFeedbackInput {
  ratedAt: string;
}

export interface ArticleFeedbackInput {
  helpful: boolean;
  reasons?: string[];
  comment?: string;
}

export interface ArticleFeedbackStat {
  slug: string;
  title: string;
  up: number;
  down: number;
  helpfulPct: number | null;
  topReasons: { reason: string; count: number }[];
}

export interface CreateSupportTicketInput {
  topic: SupportTopicId;
  message: string;
}
