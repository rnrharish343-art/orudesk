/**
 * OruDesk Local Demo Data
 *
 * Keeping sample records separate from UI components makes it easier to
 * replace them with real FastAPI responses in future phases.
 */

export const DEMO_BUSINESSES = [
  {
    id: 'biz-1',
    name: 'Kaveri Home Goods',
    initials: 'KH',
    location: 'Bengaluru, IN',
    plan: 'Retail Workspace',
  },
  {
    id: 'biz-2',
    name: 'Narmada Textiles',
    initials: 'NT',
    location: 'Coimbatore, IN',
    plan: 'Retail Workspace',
  },
  {
    id: 'biz-3',
    name: 'Deccan Craft Co.',
    initials: 'DC',
    location: 'Hyderabad, IN',
    plan: 'Retail Workspace',
  },
];

export const DEMO_USER = {
  name: 'Arjun Menon',
  role: 'Store Owner',
  email: 'arjun@kaverihome.in',
  initials: 'AM',
};

export const DEMO_NOTIFICATIONS = [
  {
    id: 'n-1',
    title: 'Workspace ready',
    description: 'Light/dark themes and navigation are active.',
    time: 'Just now',
    unread: true,
  },
  {
    id: 'n-2',
    title: 'Backend not yet linked',
    description: 'Frontend is running in local demo mode. FastAPI integration comes later.',
    time: 'Info',
    unread: false,
  },
];
