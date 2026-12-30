// What GET /v1/notifications answers.

export type Notification = {
  id: number;
  type: string;
  title: string;
  text: string;
  category: string;
  category_label: string;
  conversation: string | null;
  created_at: string;
  payload: { tainted?: boolean };
  read: boolean;
};
