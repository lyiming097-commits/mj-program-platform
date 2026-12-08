import { loadCustomer, loadCustomerContacts, loadCustomerPortrait, loadCustomerCompanyRating } from './crm-api_web.js';
import { customerRecordCompleteness } from './customer-completeness_web.js';

export async function loadCustomerCompleteness(customerId) {
  // Verify customer visibility before requesting linked records.
  const customer = await loadCustomer(customerId);
  if (!customer?.id) throw new Error('客户不存在或无权查看');
  const dealer = ['经销商', '大客户'].includes(customer.categoryLevel1);
  const [contacts, portrait, rating] = await Promise.all([
    loadCustomerContacts(customer.id), loadCustomerPortrait(customer.id),
    dealer ? loadCustomerCompanyRating(customer.id) : Promise.resolve({ profile: {} }),
  ]);
  return { customer, companyRatingLevel: Number(rating.profile?.level || 0), completeness: customerRecordCompleteness(customer, contacts, portrait.portrait || {}, rating.profile || {}) };
}
