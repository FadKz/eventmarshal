"""People-first view of the roster.

A person is still stored in a numbered roster slot (team and member number),
so grants, help requests, check-in and workspace data keep their identities.
What changes is how the event treats those slots:

* Teams are an optional group. They are shown only while Judging is on or the
  event is set up with more than one person per team. Otherwise every person
  has a slot of their own and the team name is their organisation.
* With Judging off, a walk-in never runs out of room: when every slot is taken,
  the event grows by one person. With Judging on, capacity decides stations and
  rounds, so it is still changed only by Admin.
"""
import event_config
import event_record

MAX_PEOPLE = event_config.LIMITS['participant_count'][1]


class Full(ValueError):
    pass


def grouped(s, c=None):
    """Whether this event uses teams."""
    c = c or event_config.config(s, read_only=True)
    return event_record.enabled(s, 'judging') or c['team_size'] > 1


def growable(s):
    """Whether capacity may grow on its own when a walk-in arrives."""
    return not event_record.enabled(s, 'judging')


def summary(s):
    c = event_config.config(s, read_only=True)
    return {'grouped': grouped(s, c), 'growable': growable(s), 'judging': event_record.enabled(s, 'judging'),
            'team_size': c['team_size'], 'capacity': c['participant_count'], 'max_people': MAX_PEOPLE}


def open_slot(s):
    """The first empty person slot, in roster order."""
    c = event_config.config(s)
    for pair in range(1, c['team_count'] + 1):
        row = s.roster_row(pair)
        for person in row['members'] if row else ():
            if not person['name'].strip():
                return pair, person['id']
    return None


def grow(s, count, actor='system'):
    """Add room for more people while Judging is off. Returns the new capacity.
    Only appends empty places: clocks and existing assignments are untouched."""
    if not growable(s):
        raise Full('Every place is taken. Ask Admin to increase the event size.')
    c = event_config.config(s)
    target = c['participant_count'] + count
    if count < 1 or target > MAX_PEOPLE:
        raise Full('The event has reached its limit of %d people.' % MAX_PEOPLE)
    event_config.grow_capacity(s, target, actor)
    return target


def place_walk_in(s, actor='system'):
    """Find, or with Judging off make, a free slot for one new person."""
    found = open_slot(s)
    if found:
        return found
    grow(s, 1, actor)
    found = open_slot(s)
    if not found:
        raise Full('Every place is taken. Ask Admin to increase the event size.')
    return found


def people(s):
    """Every named person, with their group only when the event uses teams."""
    show = grouped(s)
    result = []
    for row in event_config.list_roster(s):
        for person in row['members']:
            if person['name'].strip():
                result.append({'id': '%d:%d' % (row['pair'], person['id']), 'pair': row['pair'],
                               'member': person['id'], 'name': person['name'],
                               'organisation': row['partner'] if row['partner'] != 'Team %d' % row['pair'] else '',
                               'group': ('Team %d' % row['pair']) if show else None})
    return result


def label(s, pair, name=''):
    """How staff screens name a person: their name, with the team only when teams are used."""
    if grouped(s):
        return '%s · Team %d' % (name, pair) if name else 'Team %d' % pair
    return name or 'Participant'
