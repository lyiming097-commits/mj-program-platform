export function orderDetailUrl(order) {
  const url = new URL(window.location.href);
  url.pathname = '/production-order-new/';
  url.searchParams.set('orders-open', order.id);
  url.searchParams.set('orders-detail-view', 'agreements');
  url.hash = '/orders';
  return `${url.pathname}${url.search}${url.hash}`;
}
