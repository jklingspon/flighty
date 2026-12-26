export type Priced = { price: number; expected: number | null; bag_fee?: number };

export const DEAL_Z = -2;
const MISTAKE_Z = -3.5;
const ABOVE_TYPICAL_Z = 1;

function priceWithBag(fare: Priced): number {
  return fare.price + (fare.bag_fee ?? 0);
}

export function discount(fare: Priced): number | null {
  return fare.expected ? priceWithBag(fare) / fare.expected - 1 : null;
}

export function zTone(z: number | null): string {
  if (z === null) return 'dim';
  if (z <= MISTAKE_Z) return 'bad';
  if (z <= DEAL_Z) return 'accent';
  return z >= ABOVE_TYPICAL_Z ? 'dim' : '';
}
