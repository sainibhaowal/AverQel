export type QuietHoursStatus = {
  active: boolean;
  timezone: string;
  local_time: string;
  ends_at: string | null;
  next_change_at: string | null;
  duration_hours: number;
};

export type QuietHoursValue = {
  enabled: boolean;
  start_hour: number;
  end_hour: number;
  urgent_breakthrough: boolean;
  timezone: string;
};
