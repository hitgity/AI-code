"""시험용 가짜 아웃룩. 진짜 아웃룩 없이 메일감시 흐름만 확인한다(시험/자체시험.py가 씀)."""
import datetime as dt


class Atts:
    def __init__(self, names=()):
        self.names = list(names)

    @property
    def Count(self):
        return len(self.names)

    def Item(self, i):
        name = self.names[i - 1]

        class A:
            FileName = name

            def SaveAsFile(self, path):
                open(path, "w").write("fake")
        return A()

    def Add(self, path):
        self.names.append(path.replace("\\", "/").split("/")[-1])


class Mail:
    Class = 43

    def __init__(self, eid, subject, sender, minutes_ago, body="", atts=()):
        self.EntryID, self.Subject, self.SenderName = eid, subject, sender
        self.SenderEmailAddress = sender.lower().replace(" ", "") + "@example.com"
        self.ReceivedTime = dt.datetime.now() - dt.timedelta(minutes=minutes_ago)
        self.Body, self.Attachments = body, Atts(atts)
        self.To = self.CC = ""
        self.HTMLBody = "<p>원문</p>"
        self.Sent = False

    def ReplyAll(self):
        r = Mail("R-" + self.EntryID, "RE: " + self.Subject, "me", 0)
        r.To = self.SenderEmailAddress
        return r

    Reply = ReplyAll

    def Save(self):
        DB[self.EntryID] = self

    def Send(self):
        self.Sent = True


class Items(list):
    def Sort(self, key, desc):
        self.sort(key=lambda m: m.ReceivedTime, reverse=desc)

    @property
    def Count(self):
        return len(self)


MAILS = [
    Mail("E1", "[KMTC] Schedule Change Notice - SKY VICTORIA 2601S", "KMTC Busan", 30,
         "PROFORMA ETD 12/20  REVISED ETD 12/22", ["notice.pdf"]),
    Mail("E2", "부킹 확정 안내 BKG TEST123", "Forwarder", 50),
    Mail("E3", "GDANSK향 12월 운임정보", "Forwarder", 3000),
]
DB = {m.EntryID: m for m in MAILS}


class NS:
    def GetDefaultFolder(self, n):
        class F:
            Items = Items(MAILS)
        return F()

    def GetItemFromID(self, i):
        return DB[i]


class App:
    def GetNamespace(self, n):
        return NS()

    def CreateItem(self, n):
        return Mail("N1", "", "me", 0)


def Dispatch(name):
    return App()
