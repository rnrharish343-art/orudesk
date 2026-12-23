import {
  LayoutDashboard,
  Package,
  Boxes,
  MessageSquareText,
  ShoppingBag,
  Users,
  Plug,
  Settings,
} from 'lucide-react';

export const NAV_GROUPS = [
  {
    id: 'workspace',
    label: 'Workspace',
    items: [
      {
        path: '/',
        label: 'Dashboard',
        icon: LayoutDashboard,
        section: 'Workspace',
        phase: 2,
        description: 'Unified business overview with live KPIs, low-stock alerts, recent orders, and customer enquiry trends.',
        plannedFeatures: [
          'KPI summary metrics',
          'Low-stock alerts',
          'Recent orders table',
          'Recent conversations & activity',
        ],
      },
      {
        path: '/products',
        label: 'Products',
        icon: Package,
        section: 'Workspace',
        phase: 3,
        description: 'Manage your full product catalog with pricing, SKUs, categories, stock thresholds, and bulk imports.',
        plannedFeatures: [
          'Product CRUD & validation',
          'Search & category filters',
          'SKU & pricing management',
          'CSV / Excel import UI',
        ],
      },
      {
        path: '/inventory',
        label: 'Inventory',
        icon: Boxes,
        section: 'Workspace',
        phase: 3,
        description: 'Track available, low-stock, and out-of-stock quantities with clear stock adjustment workflows and audit history.',
        plannedFeatures: [
          'Stock status indicators',
          'Manual stock adjustments',
          'Movement history log',
          'Inventory search & filters',
        ],
      },
      {
        path: '/inbox',
        label: 'Inbox',
        icon: MessageSquareText,
        section: 'Workspace',
        phase: 4,
        badge: 'AI',
        description: 'Three-column omnichannel customer support inbox with Automatic / Manual AI response controls.',
        plannedFeatures: [
          'Conversation list & filters',
          'Message composer & context',
          'Customer & order side panel',
          'Auto / Manual AI mode switch',
        ],
      },
      {
        path: '/orders',
        label: 'Orders',
        icon: ShoppingBag,
        section: 'Workspace',
        phase: 5,
        description: 'Review incoming customer orders, verify payment preferences, and transition statuses from pending to confirmed or cancelled.',
        plannedFeatures: [
          'Pending / Confirmed / Cancelled',
          'Order review drawer',
          'Payment preference details',
          'Search & status filtering',
        ],
      },
      {
        path: '/customers',
        label: 'Customers',
        icon: Users,
        section: 'Workspace',
        phase: 5,
        description: 'Maintain customer profiles with contact details, complete order history, and past conversation threads.',
        plannedFeatures: [
          'Customer directory',
          'Contact & profile details',
          'Order history view',
          'Conversation history',
        ],
      },
    ],
  },
  {
    id: 'management',
    label: 'Management',
    items: [
      {
        path: '/integrations',
        label: 'Integrations',
        icon: Plug,
        section: 'Management',
        phase: 6,
        description: 'Configure your customer communication channels including WhatsApp Business, Instagram, and Website Chat.',
        plannedFeatures: [
          'WhatsApp Business card',
          'Instagram Messaging card',
          'Website Chat Widget card',
          'Configuration placeholders',
        ],
      },
      {
        path: '/settings',
        label: 'Settings',
        icon: Settings,
        section: 'Management',
        phase: 6,
        description: 'Configure your business profile, store hours, AI support behavior, and account preferences.',
        plannedFeatures: [
          'Business & store profile',
          'Operating hours',
          'AI response guidelines',
          'Account preferences',
        ],
      },
    ],
  },
];

export const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((group) => group.items);

export function getNavItemByPath(pathname) {
  return (
    ALL_NAV_ITEMS.find((item) => item.path === pathname) ||
    ALL_NAV_ITEMS[0]
  );
}
