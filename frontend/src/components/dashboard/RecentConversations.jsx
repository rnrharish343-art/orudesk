import { Link } from 'react-router-dom';
import { ArrowRight, Bot, User } from 'lucide-react';
import { Card, CardHeader, CardBody } from '../ui/Card';

/**
 * Shows the latest customer enquiries across WhatsApp, Instagram, and Web Chat.
 */
export function RecentConversations({ conversations }) {
  const unreadCount = conversations.filter((conv) => conv.unread).length;

  return (
    <Card>
      <CardHeader
        title="Recent Conversations"
        subtitle={
          unreadCount > 0
            ? `${unreadCount} unread customer enquiries`
            : 'All enquiries caught up'
        }
        action={
          <Link to="/inbox" className="btn btn-ghost btn-sm">
            Open inbox
            <ArrowRight size={14} />
          </Link>
        }
      />
      <CardBody className="card-body-flush">
        <div className="conversation-list">
          {conversations.map((conv) => {
            const isAuto = conv.mode === 'auto';
            return (
              <Link key={conv.id} to="/inbox" className="conversation-row">
                <span className="conversation-avatar" aria-hidden="true">
                  {conv.initials}
                  {conv.unread && <span className="conversation-unread-dot" />}
                </span>

                <div className="conversation-content">
                  <div className="conversation-top">
                    <span className={`conversation-name truncate ${conv.unread ? 'is-unread' : ''}`}>
                      {conv.customer}
                    </span>
                    <span className="conversation-time">{conv.time}</span>
                  </div>

                  <p className="conversation-preview truncate">{conv.lastMessage}</p>

                  <div className="conversation-tags">
                    <span className="channel-tag">{conv.channel}</span>
                    <span className={`mode-tag ${isAuto ? 'is-auto' : 'is-manual'}`}>
                      {isAuto ? <Bot size={11} /> : <User size={11} />}
                      {isAuto ? 'AI Auto' : 'Manual'}
                    </span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      </CardBody>
    </Card>
  );
}

export default RecentConversations;
