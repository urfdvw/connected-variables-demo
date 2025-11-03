import json, sys, supervisor, time

CV_JSON_START = "\x1b[?1049h"
CV_JSON_END = "\x1b[?1049l"
LINE_END = "\n"
UPDATE_PERIOD = 0.5

# helper

def update(d, u):
    """Deep Update of dict class"""
    for k, v in u.items():
        if isinstance(v, dict):
            d[k] = update(d.get(k, {}), v)
        else:
            d[k] = v
    return d

class State:
    def __init__(self, val=0):
        self._val = val
        self._last = val

    @property
    def now(self):
        return self._val

    @now.setter
    def now(self, val):
        self._last = self._val
        self._val = val

    @property
    def diff(self):
        return self._val - self._last
    
# matcher

class TargetMatcher:
    def __init__(self, target=None):
        if target is None:
            self.clear_target()
        else:
            self.target = target
        self.segment = ""
        self.mood = State()

    def push(self, segment):
        result = []
        segment = self.segment + segment
        self.segment = ""
        for i in range(len(segment) - len(self.target), len(segment)):
            if i < 0:
                continue
            tail = segment[i:]
            if tail == self.target:
                break
            if tail == self.target[: len(tail)]:
                self.segment = tail
                segment = segment[: len(segment) - len(tail)]
                break
            else:
                self.segment = ""
        parts = segment.split(self.target)
        for i in range(len(parts)):
            if i != 0:
                self.mood.now = 1
                result.append([self.target, self.mood.now, self.mood.diff])
            if len(parts[i]) > 0:
                self.mood.now = 0
                result.append([parts[i], self.mood.now, self.mood.diff])
        return result

    def clear_target(self):
        self.target = "You shall not pass! (∩๏‿‿๏)⊃━☆ﾟ.*"

class BracketMatcher:
    def __init__(self, begin_str, end_str):
        self.begin_matcher = TargetMatcher(begin_str)
        self.end_matcher = TargetMatcher(end_str)
        self.mood = State()
        self.matcher = self.begin_matcher

    def push(self, segment):
        outlet = []
        parts = self.matcher.push(segment)
        while len(parts) > 0:
            current = parts.pop(0)
            if len(current[0]) == 0:
                continue
            if current[1] == 0:
                outlet.append([current[0], self.mood.now, self.mood.diff])
                self.mood.now = self.mood.now
            else:
                self.mood.now = 1 - self.mood.now
                if self.mood.now == 1:
                    self.matcher = self.end_matcher
                else:
                    self.matcher = self.begin_matcher
                rest = [p[0] for p in parts]
                text = "".join(rest)
                parts = self.matcher.push(text)
        return outlet


def none_fun(text, branch):
    return None


class MatcherProcessor:
    def __init__(
        self,
        matcher,
        in_action=none_fun,
        enter_action=none_fun,
        exit_action=none_fun,
        out_action=none_fun,
    ):
        self.matcher = matcher
        self.in_action = in_action
        self.enter_action = enter_action
        self.exit_action = exit_action
        self.out_action = out_action
        self.through = False
        self.branch = []

    def push(self, parts):
        outlet = []
        for part_in in parts:
            for part_out in self.matcher.push(part_in):
                text = part_out[0]
                mood = part_out[1]
                diff = part_out[2]

                # print('debug', part_out)
                if diff == 1:
                    self.enter_action(text, "".join(self.branch))
                if mood == 1:
                    self.in_action(text, "".join(self.branch))
                    if self.through:
                        outlet.append(text)
                    else:
                        self.branch.append(text)
                if diff == -1:
                    self.exit_action(text, "".join(self.branch))
                    self.branch = []
                if mood == 0:
                    self.out_action(text, "".join(self.branch))
                    outlet.append(text)
        return outlet

# variable

class ConnectedVariables:
    def __init__(self):
        if getattr(self, "_inited", False):
            return

        self.vars = {}
        self.cv_processor = MatcherProcessor(
            BracketMatcher(CV_JSON_START, CV_JSON_END),
            exit_action=self.exit_action,
        )
        self.last_time_stamp = time.monotonic()

        self._inited = True

    def update(self):
        self.serial_read()
        print(CV_JSON_START + json.dumps(self.vars) + CV_JSON_END, end="")

    def heart_beat(self):
        if time.monotonic() - self.last_time_stamp > UPDATE_PERIOD:
            self.update()
            self.last_time_stamp = time.monotonic()

    def exit_action(self, text, branch):
        try:
            # parse
            serial_updates_dict = json.loads(branch.strip())
            # check
            assert all(
                [key in self.vars for key in serial_updates_dict]
            ), "get unknown variable names from serial"
            # cast type
            for key, value in serial_updates_dict.items():
                serial_updates_dict[key] = type(self.vars[key])(value)
            # echo update
            print(CV_JSON_START + json.dumps(serial_updates_dict) + CV_JSON_END, end="")
            # update
            self.vars.update(serial_updates_dict)
        except Exception as e:
            self.serial_updates = ""  # clean up bad data
            print(e)

    def define(self, var_name, initdata):
        """
        define a connected variable
        """
        assert type(var_name) == type(""), "var_name should be string"
        def getter(self):
            return self.read(var_name)
        def setter(self, var_value):
            self.write(var_name, var_value)
            
        prop = property(getter, setter)
        
        setattr(self.__class__, var_name, prop)
        self.vars[var_name] = initdata
        
        self.update()

    def serial_read(self):
        """
        read CDC data from serial buffer if any
        don't use input() in other parts of the code
        """
        # read from serial
        while n_bytes := supervisor.runtime.serial_bytes_available:
            self.cv_processor.push([sys.stdin.read(n_bytes)])

    def read(self, var_names):
        """
        read a defined variable or a list of defined variables
        """
        # type enforce
        ## convert the input to a list if it is not
        if type(var_names) != type([]):
            var_names = [var_names]
        assert all(
            [type(name) == type("") for name in var_names]
        ), "all names should be strings"
        # get updates
        self.serial_read()
        # get values
        output = [self.vars[name] for name in var_names]
        if len(output) == 1:
            return output[0]
        return output

    def write(self, var_names, var_values):
        # type enforce
        if type(var_names) != type([]):
            var_names = [var_names]
            var_values = [var_values]
        assert all(
            [type(name) == type("") for name in var_names]
        ), "all names should be strings in python"
        assert all(
            [
                type(self.vars[name]) == type(value)
                for name, value in zip(var_names, var_values)
            ]
        ), "variable type does not match in python"
        # update
        updates_dict = {name: value for name, value in zip(var_names, var_values)}
        self.vars.update(updates_dict)
        # send updates
        print(CV_JSON_START + json.dumps(updates_dict) + CV_JSON_END, end="")

    _instance = None
    _lock = None  # 可选：MP 的 _thread 不一定可用，运行时探测

    def __new__(cls, *args, **kwargs):
        # Singleton
        # 轻量线程安全（如果 _thread 可用）
        if cls._lock is None:
            try:
                import _thread
                cls._lock = _thread.allocate_lock()
            except:
                cls._lock = False  # 不可用则降级为非加锁

        if cls._instance is None:
            if cls._lock:
                with cls._lock:
                    if cls._instance is None:
                        cls._instance = super(ConnectedVariables, cls).__new__(cls)
            else:
                cls._instance = super(ConnectedVariables, cls).__new__(cls)
        return cls._instance


connected_variables = ConnectedVariables()