import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function normalizeTopicMastery(value: any) {
  if (!value || typeof value !== 'object') {
    return { percentage: 0, mastery_level: 'Evaluated' };
  }

  const earned = Number(value.earned_score ?? value.earned_score_val ?? value.earned);
  const total = Number(value.total_score ?? value.total_score_val ?? value.total);
  const rawPercentage = value.percentage ?? value.percentage_val;
  const percentage = rawPercentage !== undefined && rawPercentage !== null
    ? Number(rawPercentage)
    : total > 0
      ? Math.round((earned / total) * 1000) / 10
      : 0;

  return {
    ...value,
    percentage: Number.isFinite(percentage) ? percentage : 0,
    mastery_level: value.mastery_level ?? value.mastery_level_val ?? 'Evaluated',
  };
}

export function normalizeTopicMasteryEntries(payload: any) {
  if (typeof payload === 'string') {
    try {
      payload = JSON.parse(payload);
    } catch {
      return [];
    }
  }

  if (Array.isArray(payload)) {
    return payload
      .filter((item) => item && typeof item === 'object')
      .map((item) => [item.topic ?? 'General Concept', normalizeTopicMastery(item)] as [string, any]);
  }

  return payload && typeof payload === 'object'
    ? Object.entries(payload).map(([topic, value]) => [topic, normalizeTopicMastery(value)] as [string, any])
    : [];
}