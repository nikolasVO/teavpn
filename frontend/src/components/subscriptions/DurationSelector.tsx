import { SUBSCRIPTION_DURATIONS, type SubscriptionDuration } from "@/config/subscriptionPresentation";

interface DurationSelectorProps {
  value: SubscriptionDuration;
  onChange: (value: SubscriptionDuration) => void;
  available: readonly number[];
}

export function DurationSelector({ value, onChange, available }: DurationSelectorProps) {
  return (
    <fieldset className="catalog-duration">
      <legend>&gt; СРОК ПОДПИСКИ</legend>
      <div className="catalog-duration-options">
        {SUBSCRIPTION_DURATIONS.map((months) => {
          const enabled = available.includes(months);
          return (
            <button key={months} type="button" aria-pressed={months === value}
              title={enabled ? `${months} мес.` : "Этот срок пока отсутствует в каталоге"}
              data-testid={`subscription-duration-${months}`} onClick={() => onChange(months)}>
              <span className="catalog-duration-code" aria-hidden="true">{months === value ? "[x]" : "[ ]"}</span>
              {months === 12 ? "1 год" : `${months} мес.`}
              {!enabled && <span className="catalog-duration-unavailable">нет в каталоге</span>}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
