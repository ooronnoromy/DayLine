"""Starting points for learning roadmaps. Every step can be edited after adding."""

STARTERS = {
    "Python": ("https://docs.python.org/3/tutorial/", {
        "Basics": ["Variables, types and input", "Conditions and loops", "Functions and scope",
                   "Lists, tuples, sets and dictionaries"],
        "Writing real programs": ["Modules and packages", "Files and exceptions",
                                  "Classes and objects", "Virtual environments and pip"],
        "Going further": ["Iterators and generators", "Decorators", "Type hints",
                          "Testing with unittest or pytest"]}),
    "Django": ("https://docs.djangoproject.com/en/5.2/", {
        "First site": ["Project, apps and settings", "URLs and views", "Templates and static files"],
        "Data": ["Models and migrations", "The ORM: filter, annotate, select_related",
                 "The admin site"],
        "Real sites": ["Forms and validation", "Users and permissions", "Tests",
                       "Django REST Framework", "Deployment and security checklist"]}),
    "JavaScript": ("https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide", {
        "Language": ["Values, variables and types", "Functions and closures",
                     "Arrays, objects and destructuring", "Modules"],
        "In the browser": ["Selecting and changing the page", "Events", "Forms and fetch"],
        "Asynchronous code": ["Callbacks and promises", "async and await", "Handling errors"]}),
    "React": ("https://react.dev/learn", {
        "Describing the page": ["Components and JSX", "Props", "Lists and keys"],
        "Interaction": ["State with useState", "Forms and events", "Sharing state"],
        "Effects and structure": ["useEffect and when not to use it", "Custom hooks", "Context",
                                  "Routing", "Testing components"]}),
    "Data Structures and Algorithms": ("https://cp-algorithms.com/", {
        "Foundations": ["Time and space complexity", "Arrays and strings", "Recursion"],
        "Structures": ["Linked lists", "Stacks and queues", "Hash tables", "Trees and heaps",
                       "Graphs"],
        "Techniques": ["Sorting and binary search", "Two pointers and sliding window",
                       "Greedy algorithms", "Backtracking", "Dynamic programming",
                       "Shortest paths"]}),
    "Database Management": ("https://www.postgresql.org/docs/current/tutorial.html", {
        "Design": ["Entities and relationships", "Keys and constraints",
                   "Normal forms up to BCNF"],
        "SQL": ["Select, filter and sort", "Joins", "Grouping", "Subqueries and window functions"],
        "Inside the database": ["Indexes", "Transactions and ACID", "Isolation levels and locks",
                                "Query plans"]}),
    "Operating Systems": ("https://pages.cs.wisc.edu/~remzi/OSTEP/", {
        "Processes": ["Processes and system calls", "CPU scheduling", "Threads"],
        "Concurrency": ["Locks and semaphores", "Deadlock"],
        "Memory and storage": ["Virtual memory and paging", "Page replacement",
                               "File systems", "Disk scheduling"]}),
    "Computer Networks": ("https://gaia.cs.umass.edu/kurose_ross/", {
        "Overview": ["Layers and packets", "Delay and throughput"],
        "Upper layers": ["HTTP and DNS", "TCP and UDP", "Congestion control"],
        "Lower layers": ["IP addresses and subnets", "Routing algorithms", "Ethernet and Wi-Fi"],
        "Practice": ["Reading packets with Wireshark", "Writing a socket program"]}),
    "Artificial Intelligence": ("https://aima.cs.berkeley.edu/", {
        "Search": ["Breadth-first and depth-first search", "A* and heuristics",
                   "Games and minimax"],
        "Knowledge": ["Constraint satisfaction", "Logic and inference"],
        "Uncertainty": ["Probability and Bayes", "Markov decision processes",
                        "Reinforcement learning basics"]}),
    "Machine Learning": ("https://scikit-learn.org/stable/user_guide.html", {
        "Foundations": ["Linear algebra and statistics", "NumPy and pandas",
                        "Training, validation and test data"],
        "Models": ["Linear and logistic regression", "Decision trees and forests",
                   "Clustering", "Neural networks"],
        "Doing it well": ["Measuring a model", "Overfitting and regularisation",
                          "A complete project"]}),
    "Cloud Computing": ("https://docs.docker.com/get-started/", {
        "Foundations": ["Virtual machines and containers", "Regions, networks and storage",
                        "Access and permissions"],
        "Running software": ["Docker images and Compose", "Managed databases",
                             "Continuous integration and deployment"],
        "Operating": ["Logs and monitoring", "Scaling", "Controlling cost"]}),
    "Cybersecurity fundamentals": ("https://owasp.org/www-project-top-ten/", {
        "Foundations": ["Confidentiality, integrity and availability", "Threat modelling"],
        "Cryptography": ["Hashing and passwords", "Symmetric and public key encryption", "TLS"],
        "Web security": ["Injection", "Cross-site scripting and request forgery",
                         "Broken access control", "Fixing your own project"]}),
    "System Design": ("https://github.com/donnemartin/system-design-primer", {
        "Foundations": ["Requirements and estimates", "Latency, throughput and availability"],
        "Building blocks": ["Load balancing", "Caching", "Database replication and sharding",
                            "Queues"],
        "Practice": ["Design a link shortener", "Design a chat app", "Design a news feed"]}),
}
