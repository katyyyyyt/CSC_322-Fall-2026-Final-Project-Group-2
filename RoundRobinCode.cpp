#include <algorithm>
#include <map>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <queue>
#include <set>
#include <stdexcept>
#include <vector>

using namespace std;

using Time = long long;
constexpr Time switchCost = 2;

struct Process {
    int id;
    Time arrival, service;
};

vector<Process> readInput(istream& input) {
    int count;
    if (!(input >> count) || count < 1)
        throw runtime_error("Expected a positive process count.");
    vector<Process> jobs;
    set<int> ids;
    for (int i = 0; i < count; ++i) {
        Process p{};
        if (!(input >> p.id >> p.arrival >> p.service) || p.arrival < 0 ||
            p.service <= 0 || (!jobs.empty() && p.arrival < jobs.back().arrival) ||
            !ids.insert(p.id).second)
            throw runtime_error("Check process IDs, arrival order and CPU times.");
        jobs.push_back(p);
    }
    input >> ws;
    if (!input.eof()) throw runtime_error("Extra data after last process.");
    return jobs;
}

Time advanceClock(Time start, Time duration) {
    if (start > numeric_limits<Time>::max() - duration)
        throw runtime_error("Simulation time exceeds the supported range.");
    return start + duration;
}

// The event queue is sorted by time. The ready queue is first in, first out.
enum EventType { Arrival, StartTurn, EndTurn };
struct Event {
    EventType type;
    int job;
};

void simulate(const vector<Process>& jobs, Time quantum) {
    multimap<Time, Event> events;
    queue<int> ready;
    vector<Time> remaining;
    vector<Time> completion(jobs.size());

    // Insert arrivals first so a new arrival wins a tie with a timer interrupt.
    for (int i = 0; i < static_cast<int>(jobs.size()); ++i) {
        events.emplace(jobs[i].arrival, Event{Arrival, i});
        remaining.push_back(jobs[i].service);
    }

    Time now = 0, execution = 0, switching = 0;
    int previous = -1;
    bool cpuBusy = false;
    while (!events.empty()) {
        auto first = events.begin();
        now = first->first;
        Event event = first->second;
        events.erase(first);
        int job = event.job;

        switch (event.type) {
        case Arrival:
            ready.push(job);
            break;
        case StartTurn: {
            Time slice = min(quantum, remaining[job]);
            remaining[job] -= slice;
            execution = advanceClock(execution, slice);
            events.emplace(advanceClock(now, slice), Event{EndTurn, job});
            break;
        }
        case EndTurn:
            if (remaining[job] == 0)
                completion[job] = now;
            else
                ready.push(job);  // Unfinished process goes to the back.
            previous = job;
            cpuBusy = false;
            break;
        }

        // Handle every event at this time before choosing the next process.
        if (cpuBusy || (!events.empty() && events.begin()->first == now))
            continue;
        if (ready.empty()) {
            previous = -1;  // The CPU is idle until another process arrives.
            continue;
        }

        int next = ready.front();
        ready.pop();
        Time start = now;
        if (previous != -1 && previous != next) {
            start = advanceClock(now, switchCost);
            switching = advanceClock(switching, switchCost);
        }
        cpuBusy = true;  // This turn is reserved, including any switch time.
        events.emplace(start, Event{StartTurn, next});
    }

    long double waitSum = 0;
    for (size_t i = 0; i < jobs.size(); ++i)
        waitSum += completion[i] - jobs[i].arrival - jobs[i].service;
    cout << "Round Robin (RR) \xE2\x80\x94 Quantum = " << quantum << ":\n"
              << "  Total Time: " << now << " time units\n"
              << "  Average Waiting Time: " << waitSum / jobs.size() << " time units\n"
              << "  CPU Efficiency: " << 100.0L * execution / (execution + switching) << "%\n";
    for (size_t i = 0; i < jobs.size(); ++i)
        cout << "  Process " << jobs[i].id << ":\n"
                  << "    Service time = " << jobs[i].service << '\n'
                  << "    Turnaround time = " << completion[i] - jobs[i].arrival << '\n';
    cout << '\n';
}

int main(int argc, char* argv[]) {
    try {
        if (argc != 2) throw runtime_error("Usage: round_robin input.txt");
        ifstream input(argv[1]);
        if (!input) throw runtime_error("Could not open input file.");
        auto jobs = readInput(input);
        cout << fixed << setprecision(2);
        for (int quantum : {10, 50, 100}) {
            simulate(jobs, quantum);
        }
    } catch (const exception& error) {
        cerr << error.what() << '\n';
        return 1;
    }
}

