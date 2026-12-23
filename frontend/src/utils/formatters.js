/**
 * Formatting helpers shared across OruDesk pages.
 */

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

/**
 * Formats a number as Indian Rupees (e.g. 142850 -> "₹1,42,850").
 */
export function formatINR(amount) {
  return inrFormatter.format(amount);
}
