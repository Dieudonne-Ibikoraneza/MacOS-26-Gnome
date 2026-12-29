"""Read selected EDS calendars in a worker process using system PyGObject."""
import json
import sys

import gi

gi.require_version("ECal", "2.0")
gi.require_version("EDataServer", "1.2")
gi.require_version("ICalGLib", "3.0")
from gi.repository import ECal, EDataServer, GLib, ICalGLib


def epoch(value):
    if not value.is_date():
        if value.is_utc():
            return value.as_timet()
        zone = value.get_timezone()
        if zone:
            return value.as_timet_with_zone(zone)
    clock = (0, 0, 0) if value.is_date() else (value.get_hour(), value.get_minute(), value.get_second())
    return GLib.DateTime.new_local(value.get_year(), value.get_month(), value.get_day(), *clock).to_unix()


def read_events(start, end, counts_only):
    registry = EDataServer.SourceRegistry.new_sync(None)
    zone = ICalGLib.Timezone.get_builtin_timezone(GLib.TimeZone.new_local().get_identifier())
    events = {}
    sources = failures = 0
    for source in registry.list_enabled(EDataServer.SOURCE_EXTENSION_CALENDAR):
        settings = source.get_extension(EDataServer.SOURCE_EXTENSION_CALENDAR)
        if not settings.get_selected():
            continue
        sources += 1

        def collect(component, begin, finish, *_):
            timestamp = epoch(begin)
            uid = component.get_uid()
            key = (source.get_uid(), uid, timestamp)
            events[key] = None if counts_only else dict(uid=uid, title=component.get_summary() or "",
                start=timestamp, end=max(timestamp, epoch(finish)) if finish else timestamp,
                allDay=begin.is_date(), color=settings.get_color() or "")
            return True

        try:
            client = ECal.Client.connect_sync(source, ECal.ClientSourceType.EVENTS, 15, None)
            if zone:
                client.set_default_timezone(zone)
            client.generate_instances_sync(start, end, None, collect, None)
        except GLib.Error:
            failures += 1
    result = dict(sources=sources, failures=failures)
    if counts_only:
        result["count"] = len(events)
    else:
        result["events"] = sorted(events.values(), key=lambda e: (e["start"], not e["allDay"]))
    return result


if __name__ == "__main__":
    print(json.dumps(read_events(int(sys.argv[1]), int(sys.argv[2]), "--counts" in sys.argv[3:])))
