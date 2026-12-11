"""화면 모음 (main.py 가 여기서 가져다 써요). 실제 코드는 v_*.py 에 있어요."""
from vbase import BaseView, Card, css_color, draw_transport_icon, draw_weather_icon        # noqa: F401
from v_media import MusicView, VolumeView                                                  # noqa: F401
from v_misc import AppsView, BluetoothView                                                 # noqa: F401
from v_time import CalendarView, ClockView, EventsView                                     # noqa: F401
from v_todo import TodoView                                                               # noqa: F401
from v_weather import WeatherView                                                          # noqa: F401
