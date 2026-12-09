//Kateryna Taranenko

// CPU scheduling simulation - SRTN (Shortest Remaining Time Next, preemptive)


#include <iostream>
#include <fstream>
#include <iomanip>
#include <vector>
#include <set>
#include <string>
using namespace std;

const long long TIMER_INTERVAL = 10; // Timer interrupt every 10 time units

// Event types (smaller number goes first when time is the same)
const int FINISH = 0;  // Running -> done
const int ARRIVAL = 1; // New -> ready
const int TIMER = 2;   // Timer interrupt

struct Process {
    int number;
    long long arrival;
    long long service;   // CPU time
    long long remaining; // CPU time still needed
    long long finish;
};

struct Event {
    long long time;
    int type;
    int job; // Index of the process (-1 for timer)

    // Set keeps events sorted by time, then by type, then by job
    bool operator<(const Event& other) const {
        if (time != other.time) return time < other.time;
        if (type != other.type) return type < other.type;
        return job < other.job;
    }
};

vector<Process> jobs;
set<Event> events;                 // Event queue, sorted by time
set<pair<long long, int> > ready;  // Ready queue: (remaining time, job), shortest first

long long clock_time = 0;
int running = -1;        // Job on the CPU, -1 = CPU is idle
long long run_start = 0; // When the running job got the CPU
bool timer_on = false;
int jobs_done = 0;

// Give the CPU to the shortest job in the ready queue
void startShortest() {
    int k = ready.begin()->second;
    ready.erase(ready.begin());
    running = k;
    run_start = clock_time;
    events.insert({ clock_time + jobs[k].remaining, FINISH, k });

    // Timer stopped while CPU was idle, start it again
    if (!timer_on) {
        events.insert({ clock_time + TIMER_INTERVAL, TIMER, -1 });
        timer_on = true;
    }
}

// Take the CPU away from the running job, put it back to ready
void preempt() {
    int k = running;
    events.erase({ run_start + jobs[k].remaining, FINISH, k }); // It will not finish now
    jobs[k].remaining -= clock_time - run_start;
    ready.insert({ jobs[k].remaining, k });
    running = -1;
}

// Choose who runs now
void schedule() {
    if (ready.empty())
        return;
    if (running == -1) {
        startShortest();
        return;
    }
    long long running_left = jobs[running].remaining - (clock_time - run_start);
    if (ready.begin()->first < running_left) {
        preempt();
        startShortest();
    }
}

void runSRTN() {
    // Start with all arrivals and the first timer interrupt
    for (int i = 0; i < (int)jobs.size(); i++)
        events.insert({ jobs[i].arrival, ARRIVAL, i });
    events.insert({ TIMER_INTERVAL, TIMER, -1 });
    timer_on = true;

    while (jobs_done < (int)jobs.size()) {
        // Take the next event and move the clock to it
        Event e = *events.begin();
        events.erase(events.begin());
        clock_time = e.time;

        if (e.type == ARRIVAL) {
            ready.insert({ jobs[e.job].remaining, e.job });
        }
        else if (e.type == FINISH) {
            jobs[e.job].remaining = 0;
            jobs[e.job].finish = clock_time;
            running = -1;
            jobs_done++;
        }
        else if (e.type == TIMER) {
            // Keep the timer going only when there is work
            if (running != -1 || !ready.empty())
                events.insert({ clock_time + TIMER_INTERVAL, TIMER, -1 });
            else
                timer_on = false;
        }

        schedule();
    }
}

// Remove spaces and quotes around the name (Windows "Copy as path" adds quotes)
string cleanName(string name) {
    while (!name.empty() && (name[0] == ' ' || name[0] == '"'))
        name.erase(0, 1);
    while (!name.empty() && (name[name.size() - 1] == ' ' || name[name.size() - 1] == '"'
        || name[name.size() - 1] == '\r'))
        name.erase(name.size() - 1);
    return name;
}

bool readInput(ifstream& in) {
    int n;
    if (!(in >> n) || n <= 0) {
        cout << "First number has to be the number of processes\n";
        return false;
    }
    jobs.resize(n);
    for (int i = 0; i < n; i++) {
        if (!(in >> jobs[i].number >> jobs[i].arrival >> jobs[i].service)) {
            cout << "Not enough data, read only " << i << " processes\n";
            return false;
        }
        jobs[i].remaining = jobs[i].service;
    }
    return true;
}

void printResults(ostream& out) {
    long long total_time = clock_time;
    long long busy_time = 0, total_waiting = 0;
    for (int i = 0; i < (int)jobs.size(); i++) {
        long long turnaround = jobs[i].finish - jobs[i].arrival;
        busy_time += jobs[i].service;
        total_waiting += turnaround - jobs[i].service;
    }

    out << fixed << setprecision(2);
    out << "Shortest Remaining Time Next (SRTN) (preemptive):\n";
    out << "  Total Time: " << total_time << " time units\n";
    out << "  Average Waiting Time: " << (double)total_waiting / jobs.size() << " time units\n";
    if (total_time > 0)
        out << "  CPU Efficiency: " << 100.0 * busy_time / total_time << "%\n";
    else
        out << "  CPU Efficiency: 0.00%\n";

    for (int i = 0; i < (int)jobs.size(); i++) {
        out << "  Process " << jobs[i].number << ":\n";
        out << "    Service time = " << jobs[i].service << "\n";
        out << "    Turnaround time = " << jobs[i].finish - jobs[i].arrival << "\n";
    }
}

int main(int argc, char* argv[]) {
    string filename;
    if (argc >= 2)
        filename = argv[1];
    else {
        cout << "Input file name (or full path): ";
        getline(cin, filename);
    }

    // Keep asking until the file opens
    ifstream in(cleanName(filename));
    while (!in) {
        cout << "Cannot open file: " << cleanName(filename) << "\n";
        cout << "Put the file in the same folder as the program, or type the full path\n";
        cout << "(example: C:\\Users\\Kate\\Desktop\\input.txt)\n";
        cout << "Input file name: ";
        if (!getline(cin, filename))
            return 1;
        in.clear();
        in.open(cleanName(filename));
    }

    if (!readInput(in))
        return 1;

    runSRTN();

    printResults(cout);
    ofstream out("srtn_output.txt");
    printResults(out);
    cout << "\nResults saved to srtn_output.txt\n";
    return 0;
}